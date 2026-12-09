"""Main window of the demo simulator.

The shared window (``gui/window.py``) over example wallets, with the
assumptions editor: add a deposit, a round, a payment or a consolidation,
undo, and export the edited wallet to YAML. Nothing is written to the
original file. The examples are in the Wallet menu, and the edits that
spend the selected coins are also in the list's right click.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence

from thegreycow.core import EditError
from thegreycow.gui import session as edits
from thegreycow.gui.common import error_text, show, start_qt
from thegreycow.gui.editor import (
    ConsolidationDialog,
    DepositDialog,
    PaymentDialog,
    RoundDialog,
)
from thegreycow.gui.preferences import Draft, differences, opens_mix
from thegreycow.gui.privacy import save_file
from thegreycow.gui.session import DemoSession, Edited
from thegreycow.gui.strings import tr
from thegreycow.gui.window import CoinWindow
from thegreycow.wallet_file import WalletFileError

EDITS = ("edit_deposit", "edit_round", "edit_payment", "edit_consolidation")
SPENDS = EDITS[1:]
"""The edits that spend the coins selected in the list."""


class DemoWindow(CoinWindow):
    def __init__(self, sessions: Sequence[DemoSession], lang: str) -> None:
        if not sessions:
            raise ValueError("no wallet to show")
        self.sessions = list(sessions)
        self.titles = [s.title for s in self.sessions]
        """What each example is called: its title, "(edited)" once changed."""
        self.current = 0
        self.undo_stack: list[DemoSession] = []
        super().__init__(self.sessions[0], lang, "")
        self.hint.setText(tr("edit_hint", lang))
        self.examples = QActionGroup(self)
        for i, title in enumerate(self.titles):
            example = QAction(title, self.examples)
            example.setCheckable(True)
            example.triggered.connect(lambda _=False, i=i: self.pick_example(i))
        self.examples.actions()[0].setChecked(True)
        self._show_title()

        asks = (self.ask_deposit, self.ask_round, self.ask_payment)
        for key, slot in zip(EDITS, (*asks, self.ask_consolidation), strict=True):
            self.action(key, slot)
        self.action("edit_undo", self.undo, QKeySequence.StandardKey.Undo)
        self.action("edit_export", self.ask_export)
        menu = self.add_menu(
            "menu_wallet", ["edit_export", None, "act_settings", None, "act_quit"]
        )
        examples = menu.addMenu(tr("menu_examples", lang))
        examples.addActions(self.examples.actions())
        menu.insertMenu(menu.actions()[0], examples)
        menu.insertSeparator(menu.actions()[1])
        self.add_menu("menu_edit", [*EDITS, None, "edit_undo"])
        self.add_help_menu()
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.table.addActions([self.actions_[k] for k in SPENDS])

    def pick_example(self, index: int) -> None:
        """Show another example; its edits stay, the undo history goes."""
        if 0 <= index < len(self.sessions) and index != self.current:
            self.current = index
            self.examples.actions()[index].setChecked(True)
            self.undo_stack.clear()
            self.status.clear()
            self.notice.hide()
            self.skipped.clear()
            self._load(self.sessions[index])
            self._show_title()

    def _show_title(self) -> None:
        title = self.titles[self.current]
        self.setWindowTitle(tr("window_title", self.lang).format(title=title))

    # Assumptions editor

    def apply(self, make: Callable[[], Edited]) -> bool:
        """Apply an edit to the current wallet; a refusal goes to the
        notice instead of a blocking dialog."""
        try:
            result = make()
        except (EditError, WalletFileError, ValueError) as exc:
            self._fail(exc)
            return False
        self.undo_stack.append(self.session)
        self._replace(result.session)
        self.select_coins(result.edit.outputs)
        self.say(
            tr("edit_done", self.lang).format(
                tx=result.edit.tx, outputs=", ".join(result.edit.outputs) or "-"
            )
        )
        return True

    def _fail(self, exc: Exception) -> None:
        self.fail(tr("edit_failed", self.lang).format(error=error_text(exc, self.lang)))

    def undo(self) -> None:
        if self.undo_stack:
            self._replace(self.undo_stack.pop(), edited=bool(self.undo_stack))
            self.say(tr("edit_undone", self.lang))

    def _replace(self, session: DemoSession, *, edited: bool = True) -> None:
        index = self.current
        self.sessions[index] = session
        base = session.title
        title = tr("edited", self.lang).format(title=base) if edited else base
        self.titles[index] = title
        self.examples.actions()[index].setText(title)
        self._show_title()
        self._load(session)

    def ask_deposit(self) -> None:
        dialog = DepositDialog(self.lang, self)
        if dialog.exec():
            s = dialog.spec()
            self.apply(lambda: edits.deposit(self.session, s.amount, s.cls, s.provider))

    def ask_round(self) -> None:
        coins = self.selected_coins()
        outputs = self.session.wallet.outputs()
        total = sum(outputs[c][1].amount for c in coins)
        dialog = RoundDialog(self.lang, total, self)
        if dialog.exec():
            s = dialog.spec()
            self.apply(
                lambda: edits.coinjoin(
                    self.session,
                    coins,
                    s.denomination,
                    s.own_outputs,
                    s.k,
                    s.foreign_inputs,
                    fee=s.fee,
                    coordinator=s.coordinator,
                    remixed=s.remixed,
                )
            )

    def ask_payment(self) -> None:
        coins = self.selected_coins()
        dialog = PaymentDialog(self.lang, self)
        if dialog.exec():
            s = dialog.spec()
            self.apply(
                lambda: edits.payment(
                    self.session, coins, s.amount, fee=s.fee, address=s.address
                )
            )

    def ask_consolidation(self) -> None:
        coins = self.selected_coins()
        dialog = ConsolidationDialog(self.lang, self)
        if dialog.exec():
            s = dialog.spec()
            self.apply(lambda: edits.consolidation(self.session, coins, fee=s.fee))

    # Settings and export

    def save_settings(self, before: Draft, after: Draft) -> bool:
        """Apply what the settings window accepted. The demo keeps it in
        memory, like its other edits, until it exports."""
        if not differences(before, after):
            self.say(tr("settings_unchanged", self.lang))
            return False
        try:
            session = edits.with_draft(self.session, after)
        except (WalletFileError, ValueError) as exc:
            self._fail(exc)
            return False
        self.undo_stack.append(self.session)
        self._replace(session)
        text = tr("settings_applied", self.lang)
        if opens_mix(before, after):
            text += " " + tr("set_mix_warning", self.lang)
        self.say(text)
        return True

    def ask_export(self) -> None:
        name = save_file(self, tr("edit_export", self.lang), "YAML (*.yaml *.yml)")
        if name:
            self.export_to(Path(name))

    def export_to(self, path: Path) -> bool:
        try:
            edits.export(self.session, path)
        except (OSError, ValueError) as exc:
            self._fail(exc)
            return False
        self.say(tr("edit_exported", self.lang).format(path=path))
        return True


def run(sessions: Sequence[DemoSession], lang: str) -> int:
    app = start_qt()
    return show(app, DemoWindow(sessions, lang))


def main(path: Path | None, lang: str) -> int:
    from thegreycow.gui.session import open_source

    return run(open_source(path, lang), lang)
