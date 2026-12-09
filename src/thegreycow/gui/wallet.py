"""The app over a real wallet: ``tgc gui <dir>``.

The shared window (``gui/window.py``) on a data directory, with the
flows of the design: create the directory from
public descriptors or from a fingerprint and account xpubs, import BIP-329
labels, sync (in a thread, so the window never freezes), label a deposit,
confirm or reject a coinjoin candidate, see the exclusions before a round,
write the PSBT of a chosen combination to a file, and export BIP-329 with the
genome summary.

Whatever writes data (labels, coinjoin verdicts, a PSBT) asks first, and
what is hard to undo or changes the privacy of the data (encrypting, a new
password, revealed coins) is only in the menus. There is no toolbar: Sync is
also a button in the status
bar, beside the sync state. The app never sees a private
key: a descriptor with one is refused, as ``tgc init`` does, and the PSBT
goes unsigned to a file for the user's signer.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QLabel,
    QMessageBox,
    QPushButton,
    QToolButton,
    QWidget,
)

from thegreycow import datadir, net
from thegreycow.bip329 import LabelFileError
from thegreycow.cbf import ChainError, Progress, ProgressFn
from thegreycow.core import CANDIDATE_STATUS, fmt_number, message, sync_warning_text
from thegreycow.datadir import DataDirError
from thegreycow.gui.common import error_text, short, show, start_qt
from thegreycow.gui.dialogs import (
    CandidatesDialog,
    ExportDialog,
    InitDialog,
    LabelDialog,
    RevealDialog,
    RevelationsDialog,
    ask_new_password,
    ask_password,
)
from thegreycow.gui.preferences import Draft, change_lines, opens_mix, relaxes_r1
from thegreycow.gui.privacy import open_file, save_file
from thegreycow.gui.real import RealWallet, sync_dir
from thegreycow.gui.session import ACTIVE
from thegreycow.gui.strings import tr
from thegreycow.gui.window import CoinWindow
from thegreycow.psbt import PsbtError
from thegreycow.store import CoinjoinStatus, StoreError
from thegreycow.sync import DescriptorError, SyncReport

Syncer = Callable[[RealWallet, ProgressFn | None], SyncReport]


@dataclass(frozen=True)
class Done[T]:
    """What a write returned, when it was confirmed and went well."""

    value: T


USER_ERRORS = (
    ChainError,
    DataDirError,
    DescriptorError,
    LabelFileError,
    PsbtError,
    StoreError,
    OSError,
    ValueError,
)


class SyncWorker(QObject):
    """Runs one sync away from the window's thread."""

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)

    def __init__(self, wallet: RealWallet, syncer: Syncer) -> None:
        super().__init__()
        self.wallet = wallet
        self.syncer = syncer

    def run(self) -> None:
        try:
            report = self.syncer(self.wallet, self.progress.emit)
        except ChainError as exc:
            self.failed.emit(exc.text(self.wallet.lang))
        except Exception as exc:  # BDK and Electrum raise their own types
            self.failed.emit(str(exc) or type(exc).__name__)
        else:
            self.done.emit(report)


class WalletWindow(CoinWindow):
    def __init__(self, wallet: RealWallet, *, syncer: Syncer = sync_dir) -> None:
        self.wallet = wallet
        self.syncer = syncer
        self.sync_thread: QThread | None = None
        self.worker: SyncWorker | None = None
        self.route_warning: str | None = None
        """The no-Tor warning of the last sync, for the hint line."""
        lang = wallet.lang
        title = tr("wallet_title", lang).format(name=wallet.path.name)
        super().__init__(wallet.session(), lang, title)
        self.destination.setPlaceholderText(tr("destination_wallet", lang))
        self.sync_state = QLabel()
        self.statusBar().addPermanentWidget(self.sync_state)

        self.action("act_sync", self.start_sync, QKeySequence.StandardKey.Refresh)
        self.action("act_import", self.ask_import)
        self.action("act_export", self.ask_export_labels)
        self.action("act_encrypt", self.ask_encrypt)
        self.action("act_password", self.ask_password)
        self.action("act_label", self.ask_label)
        self.action("act_candidates", self.ask_candidates)
        self.action("act_reveal", self.ask_reveal)
        self.action("act_revelations", self.ask_revelations)
        self._show_encryption()
        self.add_menu(
            "menu_wallet",
            [
                "act_sync",
                None,
                "act_import",
                "act_export",
                None,
                "act_encrypt",
                "act_password",
                "act_settings",
                None,
                "act_quit",
            ],
        )
        self.add_menu(
            "menu_coins",
            ["act_label", "act_candidates", None, "act_reveal", "act_revelations"],
        )
        self.add_help_menu()
        self.sync_button = QToolButton()
        self.sync_button.setDefaultAction(self.actions_["act_sync"])
        self.sync_button.setAutoRaise(True)
        self.statusBar().addPermanentWidget(self.sync_button)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.table.addActions([self.actions_[k] for k in ("act_label", "act_reveal")])

        self.selector_note.setText(tr("psbt_hint", lang))
        self.psbt_button = QPushButton(tr("act_psbt", lang))
        self.psbt_button.clicked.connect(self.ask_psbt)
        self.psbt_max_button = QPushButton(tr("act_psbt_max", lang))
        self.psbt_max_button.clicked.connect(self.ask_psbt_max)
        self.selector_buttons.addWidget(self.psbt_button)
        self.selector_buttons.addWidget(self.psbt_max_button)
        self._show_pending()

    # Helpers

    def confirm(self, text: str) -> bool:
        """Ask before writing anything (the tests replace it)."""
        answer = QMessageBox.question(self, tr("confirm_title", self.lang), text)
        return answer == QMessageBox.StandardButton.Yes

    def write[T](self, question: str | None, do: Callable[[], T]) -> Done[T] | None:
        """Ask (unless ``question`` is None), run ``do`` and show what the
        store holds now. None when the user says no or it fails; the error
        is then in the notice."""
        if question is not None and not self.confirm(question):
            return None
        try:
            value = do()
        except USER_ERRORS as exc:
            self._fail(exc)
            return None
        self.reload()
        return Done(value)

    def reload(self) -> None:
        """Show what the store holds now, keeping the selected coins."""
        coins = self.selected_coins()
        self._load(self.wallet.session())
        self.select_coins(coins)
        self._show_pending()

    def _fail(self, exc: Exception) -> None:
        self.fail(tr("edit_failed", self.lang).format(error=error_text(exc, self.lang)))

    def _show_pending(self) -> None:
        pending = self.wallet.pending()
        unlabelled = self.wallet.unlabelled()
        notes = []
        if unlabelled:
            notes.append(tr("unlabelled_note", self.lang).format(n=len(unlabelled)))
        if pending:
            notes.append(tr("pending_candidates", self.lang).format(n=len(pending)))
        if self.wallet.reads_filters():
            notes.append(message("cbf_unconfirmed", self.lang))
        if self.route_warning is not None:
            notes.append(message(self.route_warning, self.lang))
        self.hint.setText(" ".join([tr("wallet_hint", self.lang), *notes]))

    def _show_encryption(self) -> None:
        """Encrypt while the directory is plain, change the password after."""
        encrypted = self.wallet.encrypted
        self.actions_["act_encrypt"].setVisible(not encrypted)
        self.actions_["act_password"].setVisible(encrypted)

    # Password

    def ask_password(self) -> None:
        """``tgc passwd``."""
        lang = self.lang
        password = ask_new_password(tr("new_password_title", lang), lang, self)
        if password is None:
            return
        try:
            self.wallet = self.wallet.change_password(password)
        except USER_ERRORS as exc:
            self._fail(exc)
            return
        text = tr("password_changed", lang)
        if not password:
            text += " " + tr("no_password", lang)
        self.say(text)

    def ask_encrypt(self) -> None:
        """``tgc encrypt``: a checked encrypted copy, then the plain files go
        only if the user agrees."""
        lang = self.lang
        password = ask_new_password(tr("new_password_title", lang), lang, self)
        if password is None:
            return
        try:
            files = self.wallet.encrypt(password)
        except USER_ERRORS as exc:
            self._fail(exc)
            return
        names = "\n".join(f.name for f in files)
        if not self.confirm(tr("encrypt_confirm", lang).format(files=names)):
            self.wallet.discard_encrypt()
            self.say(tr("encrypt_kept", lang))
            return
        self.wallet = self.wallet.finish_encrypt(password)
        self._show_encryption()
        self.say(tr("encrypt_done", lang))

    # Sync

    def start_sync(self) -> None:
        if self.sync_thread is not None:
            return
        self.actions_["act_sync"].setEnabled(False)
        self.sync_state.setText(tr("syncing", self.lang))
        thread = QThread(self)
        worker = SyncWorker(self.wallet, self.syncer)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(self._synced)
        worker.failed.connect(self._sync_failed)
        worker.progress.connect(self._sync_progress)
        worker.done.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(self._sync_ended)
        self.sync_thread, self.worker = thread, worker
        thread.start()

    def syncing(self) -> bool:
        return self.sync_thread is not None

    def _synced(self, report: SyncReport) -> None:
        self.route_warning = net.warning_key(
            report.route, not self.wallet.reads_filters()
        )
        self.reload()
        lang = self.lang
        lines = [
            message(
                "cli_synced",
                lang,
                tip=report.tip_height,
                txs=len(self.session.wallet.transactions),
                unspent=len(self.session.wallet.unspent()),
            )
        ]
        lines += [sync_warning_text(w, lang) for w in report.converted.warnings]
        if report.new_candidates:
            lines.append(
                tr("new_candidates", lang).format(n=len(report.new_candidates))
            )
        self.sync_state.setText(tr("synced_at", lang).format(tip=report.tip_height))
        self.say(" ".join(lines))

    def _sync_progress(self, p: Progress) -> None:
        self.sync_state.setText(
            message(
                "cbf_progress",
                self.lang,
                n=p.descriptor + 1,
                total=p.descriptors,
                percent=p.percent,
                height=p.height,
            )
        )

    def _sync_failed(self, error: str) -> None:
        self.sync_state.clear()
        self.fail(tr("sync_failed", self.lang).format(error=error))

    def _sync_ended(self) -> None:
        if self.worker is not None:
            self.worker.deleteLater()
        if self.sync_thread is not None:
            self.sync_thread.deleteLater()
        self.sync_thread = self.worker = None
        self.actions_["act_sync"].setEnabled(True)

    # Settings

    def save_settings(self, before: Draft, after: Draft) -> bool:
        """Confirm and write what the settings window accepted."""
        lang = self.lang
        lines = change_lines(before, after, lang)
        if not lines:
            self.say(tr("settings_unchanged", lang))
            return False
        if relaxes_r1(before, after):
            lines.append("")
            lines.append(tr("set_r1_warning", lang))
        if opens_mix(before, after):
            lines.append("")
            lines.append(tr("set_mix_warning", lang))
        question = tr("confirm_settings", lang).format(changes="\n".join(lines))
        if self.write(question, lambda: self.wallet.save_settings(after)) is None:
            return False
        self.say(tr("settings_saved", lang))
        return True

    # Labels

    def ask_label(self) -> None:
        coins = [c for c in self.selected_coins() if c in self.wallet.deposits()]
        dialog = LabelDialog(
            self.wallet.deposits(),
            self.wallet.unlabelled(),
            coins[0] if coins else None,
            self.lang,
            self,
            suggestions=self.wallet.suggestions_for,
        )
        if dialog.exec():
            self.label(dialog.ref(), dialog.tag())

    def label(self, ref: str, tag: str) -> bool:
        question = tr("confirm_label", self.lang).format(ref=ref, tag=tag)
        if self.write(question, lambda: self.wallet.label(ref, tag)) is None:
            return False
        text = message("cli_labelled", self.lang, ref=short(ref), tag=tag)
        note = self.wallet.payjoin_note(ref)
        self.say(text if note is None else f"{text} {note}")
        return True

    # Revealed coins

    def _load_refs(self) -> str:
        name = open_file(self, tr("act_reveal_file", self.lang), "CSV, TXT (*)")
        if not name:
            return ""
        return Path(name).read_text(encoding="utf-8-sig", errors="replace")

    def ask_reveal(self) -> None:
        dialog = RevealDialog(
            self.selected_coins(), self.lang, self, load=self._load_refs
        )
        if dialog.exec():
            self.reveal(dialog.revelation(), dialog.refs_text())

    def reveal(self, name: str, text: str) -> bool:
        """Count first, ask, then write: nothing is saved without a yes."""
        lang = self.lang
        try:
            count = self.wallet.reveal(name, text, apply=False)
        except USER_ERRORS as exc:
            self._fail(exc)
            return False
        done = message(
            "cli_reveal_done", lang, name=name, added=count.added, already=count.already
        )
        if not count.added:
            self.say(done)
            return False
        question = tr("confirm_reveal", lang).format(
            name=name,
            added=count.added,
            already=count.already,
            foreign=count.foreign,
            malformed=count.malformed,
        )
        if self.write(question, lambda: self.wallet.reveal(name, text)) is None:
            return False
        self.say(done)
        return True

    def ask_revelations(self) -> None:
        try:
            rows = self.wallet.revelations()
        except USER_ERRORS as exc:
            self._fail(exc)
            return
        dialog = RevelationsDialog(rows, self.lang, self)

        def drop(name: str) -> None:
            if self.drop_revelation(name):
                dialog.accept()

        dialog.drop.connect(drop)
        dialog.exec()

    def drop_revelation(self, name: str) -> bool:
        lang = self.lang
        question = tr("confirm_reveal_drop", lang).format(name=name)
        done = self.write(question, lambda: self.wallet.drop_revelation(name))
        if done is None:
            return False
        self.say(message("cli_reveal_dropped", lang, name=name, n=done.value))
        return True

    def ask_import(self) -> None:
        name = open_file(self, tr("act_import", self.lang), "BIP-329 (*.jsonl *.json)")
        if name:
            self.import_labels(Path(name))

    def import_labels(self, path: Path) -> bool:
        question = tr("confirm_import", self.lang).format(path=path)
        done = self.write(question, lambda: self.wallet.import_labels(path))
        if done is None:
            return False
        applied = done.value
        lang = self.lang
        if applied.assigned:
            text = tr("imported", lang).format(n=len(applied.assigned))
        else:
            text = message("cli_nothing_assigned", lang)
        kept = datadir.kept_until_sync(applied.warnings)
        if kept:
            text += " " + tr("import_kept", lang).format(n=len(kept))
        others = len(applied.warnings) - len(kept)
        if others:
            text += " " + tr("with_warnings", lang).format(n=others)
        suggested = self.wallet.suggested()
        if suggested:
            text += " " + tr("import_suggested", lang).format(n=suggested)
        self.say(text)
        return True

    def ask_export_labels(self) -> None:
        dialog = ExportDialog(self.lang, self)
        if not dialog.exec():
            return
        name = save_file(self, tr("act_export", self.lang), "BIP-329 (*.jsonl)")
        if name:
            self.export_labels(Path(name), with_summary=dialog.with_summary())

    def export_labels(self, path: Path, *, with_summary: bool) -> bool:
        profile = self.session.profile(ACTIVE)
        try:
            done = self.wallet.export_labels(path, profile, with_summary=with_summary)
        except USER_ERRORS as exc:
            self._fail(exc)
            return False
        lang = self.lang
        text = message("cli_written", lang, n=done.records, path=path)
        if done.warnings:
            text += " " + tr("with_warnings", lang).format(n=len(done.warnings))
        self.say(text)
        return True

    # Coinjoin candidates

    def ask_candidates(self) -> None:
        try:
            rows = self.wallet.candidates()
        except USER_ERRORS as exc:
            self._fail(exc)
            return
        coordinator = self.session.wallet_file.app.coordinator
        dialog = CandidatesDialog(rows, self.lang, self, coordinator=coordinator)
        dialog.verdict.connect(self.set_candidate)
        dialog.exec()

    def set_candidate(self, txid: str, confirmed: bool, coordinator: str) -> bool:
        status = CoinjoinStatus.CONFIRMED if confirmed else CoinjoinStatus.REJECTED
        lang = self.lang
        shown = CANDIDATE_STATUS[status.value][lang]
        question = tr("confirm_candidate", lang).format(txid=txid, status=shown)
        verdict = coordinator.strip() or None

        def store() -> None:
            self.wallet.set_candidate(txid, status, verdict)

        if self.write(question, store) is None:
            return False
        self.say(message("cli_candidate_set", lang, txid=txid, status=shown))
        return True

    # PSBT

    def ask_psbt(self) -> None:
        name = save_file(self, tr("act_psbt", self.lang), "PSBT (*.psbt)")
        if name:
            self.write_psbt(Path(name))

    def ask_psbt_max(self) -> None:
        name = save_file(self, tr("act_psbt_max", self.lang), "PSBT (*.psbt)")
        if name:
            self.write_max_psbt(Path(name))

    def write_max_psbt(self, path: Path) -> bool:
        """``tgc send --max``: the most without a serious warning, all to the
        destination and no change, with the active profile and the fee rate."""
        lang = self.lang
        destination = self.destination.text().strip()
        if not destination:
            self.fail(tr("psbt_no_destination", lang))
            return False
        result = self.session.max_spend(ACTIVE, self.feerate.value(), destination)
        chosen = result.no_serious
        if chosen is None:
            label = self.session.profile_label(ACTIVE)
            self.fail(tr("psbt_no_max", lang).format(profile=label))
            return False
        self.select_coins(chosen.coins)
        amount = fmt_number(chosen.amount, lang)
        question = tr("confirm_psbt_max", lang).format(
            path=path, amount=amount, to=destination, n=len(chosen.coins)
        )
        if not self.confirm(question):
            return False
        try:
            built = self.wallet.write_psbt(
                path,
                chosen.coins,
                destination,
                chosen.amount,
                chosen.fees,
                chosen.report,
            )
        except USER_ERRORS as exc:
            self._fail(exc)
            return False
        self.say(
            tr("psbt_max_written", lang).format(
                path=path, amount=amount, txid=built.txid
            )
        )
        return True

    def write_psbt(self, path: Path) -> bool:
        """The PSBT of the option last clicked (the first if none was), for
        the payment the selector shows. The search runs again first, so the
        PSBT always matches the fields as they are."""
        lang = self.lang
        destination = self.destination.text().strip()
        if not destination:
            self.fail(tr("psbt_no_destination", lang))
            return False
        before = self.selection
        wanted = (
            tuple(before.proposals[self.chosen_option].coins)
            if before is not None and before.proposals
            else None
        )
        self._run_selector()
        selection = self.selection
        if selection is None or not selection.proposals:
            self.fail(tr("psbt_no_option", lang))
            return False
        coins = [tuple(p.coins) for p in selection.proposals]
        if wanted is not None and wanted not in coins:
            self.fail(tr("psbt_option_gone", lang))
            return False
        option = 0 if wanted is None else coins.index(wanted)
        self.chosen_option = option
        chosen = selection.proposals[option]
        self.choices.mark(chosen.coins)
        amount = self.amount.value()
        question = tr("confirm_psbt", lang).format(
            n=option + 1, amount=fmt_number(amount, lang), to=destination, path=path
        )
        if not self.confirm(question):
            return False
        try:
            built = self.wallet.write_psbt(
                path, chosen.coins, destination, amount, chosen.fees, chosen.report
            )
        except USER_ERRORS as exc:
            self._fail(exc)
            return False
        self.choices.mark(chosen.coins)
        self.say(
            message("cli_psbt_written", lang, n=option + 1, path=path, txid=built.txid)
        )
        return True


def open_wallet(
    path: Path, lang: str, parent: QWidget | None = None
) -> RealWallet | None:
    """The wallet of ``path``; if the directory is not initialized yet, ask
    for its descriptors and a password and create it. An encrypted one asks
    for its password until it opens. None when the user gives up."""
    password = ""
    if datadir.has_store(path):
        if datadir.is_plain(path):
            QMessageBox.warning(
                parent,
                tr("plain_title", lang),
                tr("plain_store", lang).format(path=path),
            )
        else:
            while True:
                typed = ask_password(path, lang, parent)
                if typed is None:
                    return None
                try:
                    done = datadir.initialized(path, typed)
                except DataDirError as exc:
                    QMessageBox.warning(
                        parent, tr("password_title", lang), error_text(exc, lang)
                    )
                    continue
                password = typed
                break
            if done:
                return RealWallet(path, lang, password)
    if datadir.initialized(path, password):
        return RealWallet(path, lang, password)
    dialog = InitDialog(path, lang, parent)
    while dialog.exec():
        new = dialog.password()
        if new is None:
            QMessageBox.warning(
                parent, tr("init_failed", lang), tr("password_mismatch", lang)
            )
            continue
        try:
            wallet = RealWallet.create(path, dialog.config(), lang, new)
        except USER_ERRORS as exc:
            QMessageBox.warning(parent, tr("init_failed", lang), error_text(exc, lang))
            continue
        if not new:
            QMessageBox.information(
                parent, tr("password_title", lang), tr("no_password", lang)
            )
        return wallet
    return None


def main(path: Path, lang: str) -> int:
    app = start_qt()
    wallet = open_wallet(path, lang)
    if wallet is None:
        return 0
    return show(app, WalletWindow(wallet))
