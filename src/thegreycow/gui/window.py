"""What the demo and the real wallet share: the coin list, the tabs that look
at its coins, the status bar
and the notice for errors.

Everything is shown for the active profile only. The maximums are a strip
above the list, since they describe the whole wallet. The tabs go by task,
the main one first: Selector, Pockets, Spend bench, Roundtrips, Exclusions, and
the detail of one coin (the Tree, with its genome) last. Clicking a group
anywhere (a figure, a
card, a row) selects its coins in the list, and the list marks back where
the selected coins appear. The destination and the fee rate sit above the
tabs, since several of them use them. There is no toolbar: each order is
in its menu, and in the list's right click when it acts on the selection.
Everything shown comes from ``DemoSession``, which asks the core.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import (
    QAbstractTableModel,
    QItemSelection,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
    QTimer,
)
from PySide6.QtGui import QAction, QBrush, QColor, QKeySequence, QShowEvent
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStyle,
    QTableView,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from thegreycow import __version__
from thegreycow.core import (
    Report,
    Selection,
    apart_line,
    eval_waiting_line,
    fmt_anonset,
    fmt_number,
    left_out_line,
    max_spend,
    message,
    needed_line,
    offered_max,
    offers_cut,
    plan_cuts,
    report_lines,
    waiting_lines,
)
from thegreycow.gui import session as edits
from thegreycow.gui.choices import Card, CardList, PocketList, proposal_card
from thegreycow.gui.colours import GROUP_COLOURS, pocket_colour, tint
from thegreycow.gui.common import (
    InfoRow,
    select_rows,
    selected_rows,
    short,
    short_ids,
    text_view,
)
from thegreycow.gui.cuts import CutPanel, plan_cards
from thegreycow.gui.exclusions import ExclusionPanel
from thegreycow.gui.maxtable import MaxStrip
from thegreycow.gui.preferences import Draft
from thegreycow.gui.session import ACTIVE, CoinRow, DemoSession
from thegreycow.gui.settings import SettingsDialog
from thegreycow.gui.strings import tr
from thegreycow.gui.tree import TreeLegend, TreeView

COLUMNS = ("col_coin", "col_amount", "col_group", "col_chain", "col_recipient")
GROUP_COLUMN = COLUMNS.index("col_group")
# Widest the origin column gets; a longer origin is elided and the whole
# text is in its tooltip, so the list fits beside the tabs.
ORIGIN_WIDTH = 170
ROUNDS_COLUMN = "col_rounds"
POCKET_COLUMN = "col_pocket"
SKIP_COLUMN = "col_skip"
HEADERS = (*COLUMNS, ROUNDS_COLUMN, POCKET_COLUMN, SKIP_COLUMN)
POCKET_INDEX = HEADERS.index(POCKET_COLUMN)
SKIP_INDEX = HEADERS.index(SKIP_COLUMN)

Index = QModelIndex | QPersistentModelIndex


class CoinTableModel(QAbstractTableModel):
    """The unspent coins of a session. Only the "not in the Selector" box
    can be changed: it edits ``skipped``, a set the window owns and never
    stores."""

    def __init__(
        self, rows: Sequence[CoinRow], lang: str, skipped: set[str] | None = None
    ) -> None:
        super().__init__()
        self.rows = list(rows)
        self.lang = lang
        self.headers = [tr(k, lang) for k in HEADERS]
        self.pockets: dict[str, tuple[str, str]] = {}
        self.skipped = set() if skipped is None else skipped

    def set_pockets(self, marks: dict[str, tuple[str, str]]) -> None:
        """Label and colour of each coin's pocket (none: apart)."""
        self.pockets = marks
        column = POCKET_INDEX
        if self.rows:
            self.dataChanged.emit(
                self.index(0, column), self.index(len(self.rows) - 1, column)
            )

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.headers)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> str | None:
        if (
            role == Qt.ItemDataRole.DisplayRole
            and orientation is Qt.Orientation.Horizontal
        ):
            return self.headers[section]
        return None

    def data(
        self, index: Index, role: int = Qt.ItemDataRole.DisplayRole
    ) -> str | QBrush | Qt.CheckState | None:
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        if index.column() == SKIP_INDEX:
            if role == Qt.ItemDataRole.CheckStateRole:
                skipped = row.coin in self.skipped
                return Qt.CheckState.Checked if skipped else Qt.CheckState.Unchecked
            if role == Qt.ItemDataRole.ToolTipRole:
                return tr("skip_tip", self.lang)
            return None
        pocket = index.column() == POCKET_INDEX
        if pocket and row.coin in self.pockets:
            label, colour = self.pockets[row.coin]
            if role == Qt.ItemDataRole.DisplayRole:
                return label
            if role == Qt.ItemDataRole.BackgroundRole:
                return QBrush(QColor(colour))
            if role == Qt.ItemDataRole.ForegroundRole:
                return QBrush(QColor("#ffffff"))
        if role == Qt.ItemDataRole.DisplayRole:
            return self._cell(row, index.column())
        if role == Qt.ItemDataRole.ToolTipRole and index.column() == 0:
            return row.coin
        if index.column() == GROUP_COLUMN and row.group_id is not None:
            if role == Qt.ItemDataRole.ToolTipRole:
                return tr("group_tip", self.lang).format(
                    origin=row.origin, group=row.group
                )
            if role == Qt.ItemDataRole.BackgroundRole:
                # The group is the sensitivity, the text is the origin.
                return QBrush(tint(GROUP_COLOURS[row.group_id]))
        return None

    def flags(self, index: Index) -> Qt.ItemFlag:
        base = super().flags(index)
        if index.isValid() and index.column() == SKIP_INDEX:
            return base | Qt.ItemFlag.ItemIsUserCheckable
        return base

    def setData(
        self, index: Index, value: object, role: int = Qt.ItemDataRole.EditRole
    ) -> bool:
        if not index.isValid() or index.column() != SKIP_INDEX:
            return False
        if role != Qt.ItemDataRole.CheckStateRole:
            return False
        coin = self.rows[index.row()].coin
        checked = value in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
        if checked:
            self.skipped.add(coin)
        else:
            self.skipped.discard(coin)
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])
        return True

    def _cell(self, row: CoinRow, column: int) -> str:
        lang = self.lang
        values = (
            short(row.coin),
            fmt_number(row.amount, lang),
            row.origin or tr("unlabelled", lang),
            fmt_anonset(row.chain, lang),
            fmt_anonset(row.recipient, lang),
            "" if row.rounds_left is None else str(row.rounds_left),
            "",
            "",
        )
        return values[column]


class Notice(QFrame):
    """An error, in view inside the window until it is closed or the next
    order goes well (a status line would cover it with the next message)."""

    def __init__(self, lang: str) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        icon = QLabel()
        warning = QStyle.StandardPixmap.SP_MessageBoxWarning
        icon.setPixmap(self.style().standardIcon(warning).pixmap(24, 24))
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        close = QToolButton()
        close.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogCloseButton)
        )
        close.setToolTip(tr("notice_close", lang))
        close.setAccessibleName(tr("notice_close", lang))
        close.clicked.connect(self.hide)
        layout = QHBoxLayout(self)
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.label, 1)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        self.hide()

    def show_text(self, text: str) -> None:
        self.label.setText(text)
        self.show()

    def text(self) -> str:
        """What it says, or "" while closed."""
        return "" if self.isHidden() else self.label.text()


class CoinWindow(QMainWindow):
    """The base of both windows. A subclass adds its menus and
    what it writes; this class only reads the session."""

    def __init__(self, session: DemoSession, lang: str, title: str) -> None:
        super().__init__()
        self.lang = lang
        self.session = session
        self.report: Report | None = None
        """The Spend bench's verdict of the selected coins."""
        self.skipped: set[str] = set()
        """Coins ticked "not in the Selector": only while the window is open."""
        self.shown: str | None = None
        """The coin whose genome is shown: the last one clicked. The tree
        shows every selected coin."""
        self.selection: Selection | None = None
        self.chosen_option = 0
        """Index of the selector card last clicked (0: the first)."""
        self.pocket_marks: dict[str, tuple[str, str]] = {}
        self.actions_: dict[str, QAction] = {}
        self.setWindowTitle(title)

        self.strip = MaxStrip(lang)
        self.strip.picked.connect(self._coins_picked)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.notice = Notice(lang)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.statusBar().addWidget(self.status, 1)

        self.table = QTableView()
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)

        self.destination = QLineEdit()
        self.destination.setPlaceholderText(tr("destination_demo", lang))
        self.destination.editingFinished.connect(self._refresh_bench)
        self.feerate = QDoubleSpinBox()
        self.feerate.setRange(0.1, 10_000)
        self.feerate.setValue(2.0)
        self.feerate.valueChanged.connect(self._feerate_changed)

        self.tree_view = TreeView()
        self.tree_view.coinPicked.connect(self._coin_picked)
        self.genome_title = QLabel()
        self.genome_title.setStyleSheet("font-weight: bold;")
        self.genome_view = text_view()
        """The genome of the coin shown, or of the one clicked in the tree."""
        self.bench_view = text_view()
        self.height_box = QSpinBox()
        self.height_box.setRange(0, 10_000_000)
        self.height_box.valueChanged.connect(self._refresh_bench)
        self.amount = QSpinBox()
        self.amount.setRange(1, 2_100_000_000)
        self.amount.setValue(100_000)
        self.search = QPushButton(tr("search", lang))
        self.search.clicked.connect(self._run_selector)
        self.choices = CardList()
        self.choices.picked.connect(self._option_picked)
        self.pocket_list = PocketList()
        self.pocket_list.picked.connect(
            lambda coins: self._coins_picked(coins, "pocket_selected")
        )
        self.exclusion_panel = ExclusionPanel(lang)
        self.exclusion_panel.changed.connect(self._refresh_exclusions)
        self.exclusion_panel.picked.connect(self._coins_picked)
        self.exclusion_panel.copy.clicked.connect(self._calls_copied)
        self.cut_panel = CutPanel(lang)
        self.cut_panel.bind(
            lambda: (self.session.wallet, self.session.profile(ACTIVE)),
            self.feerate.value,
        )
        self.cut_panel.picked.connect(self._coins_picked)

        self.settings_action = self.action(
            "act_settings", self.ask_settings, QKeySequence.StandardKey.Preferences
        )
        self.action("act_quit", self.close, QKeySequence.StandardKey.Quit)
        self.action("act_about", self.about)
        self.action("act_about_qt", self.about_qt)

        self.setCentralWidget(self._layout())
        self._load(session)

    # Orders

    def action(
        self,
        key: str,
        slot: Callable[[], object],
        shortcut: QKeySequence.StandardKey | str | None = None,
    ) -> QAction:
        """One order, defined once: the menus and the right click share it."""
        act = QAction(tr(key, self.lang), self)
        act.triggered.connect(lambda _=False: slot())
        if shortcut is not None:
            act.setShortcut(QKeySequence(shortcut))
        self.actions_[key] = act
        return act

    def add_menu(self, key: str, keys: Sequence[str | None]) -> QMenu:
        """A menu of the bar with these orders; None is a separator."""
        menu = self.menuBar().addMenu(tr(key, self.lang))
        for k in keys:
            if k is None:
                menu.addSeparator()
            else:
                menu.addAction(self.actions_[k])
        return menu

    def add_help_menu(self) -> None:
        self.add_menu("menu_help", ["act_about", "act_about_qt"])

    def about(self) -> None:
        text = tr("about_text", self.lang).format(version=__version__)
        QMessageBox.about(self, tr("act_about", self.lang), text)

    def about_qt(self) -> None:
        """Qt's own box, opened once the menu has closed and owned by this
        window: opened straight from the menu, on X11 the closing menu could
        keep the mouse and the OK button did not respond."""
        QTimer.singleShot(
            0, lambda: QMessageBox.aboutQt(self, tr("act_about_qt", self.lang))
        )

    def say(self, text: str) -> None:
        """The result of an order, in the status bar; it closes the notice."""
        self.status.setText(text)
        self.notice.hide()

    def fail(self, text: str) -> None:
        """An error: in the notice, which stays until closed."""
        self.status.clear()
        self.notice.show_text(text)

    def ask_settings(self) -> None:
        dialog = SettingsDialog(self.draft(), self.lang, self)
        if dialog.exec():
            self.save_settings(dialog.start, dialog.draft)

    def draft(self) -> Draft:
        return edits.draft(self.session)

    def save_settings(self, before: Draft, after: Draft) -> bool:
        raise NotImplementedError

    # Layout

    def _layout(self) -> QWidget:
        lang = self.lang
        bench = QWidget()
        bench_layout = QVBoxLayout(bench)
        form = QFormLayout()
        form.addRow(tr("height", lang), self.height_box)
        bench_layout.addLayout(form)
        bench_layout.addWidget(self.bench_view, 1)

        selector = QWidget()
        selector_layout = QVBoxLayout(selector)
        sform = QFormLayout()
        sform.addRow(tr("amount", lang), self.amount)
        selector_layout.addLayout(sform)
        selector_layout.addWidget(self.search)
        self.selector_note = QLabel(tr("no_psbt", lang))
        self.selector_note.setWordWrap(True)
        selector_layout.addWidget(self.selector_note)
        self.selector_buttons = QVBoxLayout()
        """Where the real wallet puts its PSBT buttons."""
        selector_layout.addLayout(self.selector_buttons)
        selector_layout.addWidget(self.choices, 1)

        tree = QWidget()
        tree_layout = QVBoxLayout(tree)
        tree_layout.addWidget(TreeLegend(lang))
        genome = QWidget()
        genome_layout = QVBoxLayout(genome)
        genome_layout.setContentsMargins(0, 0, 0, 0)
        genome_layout.addWidget(self.genome_title)
        genome_layout.addWidget(self.genome_view, 1)
        # The tree above its genome, with a handle between them to give
        # either more room.
        parts = QSplitter(Qt.Orientation.Vertical)
        parts.setChildrenCollapsible(False)
        parts.addWidget(self.tree_view)
        parts.addWidget(genome)
        parts.setSizes([300, 200])
        tree_layout.addWidget(parts, 1)

        pockets = QWidget()
        pockets_layout = QVBoxLayout(pockets)
        pockets_layout.addWidget(
            InfoRow(tr("pockets_short", lang), tr("pockets_about", lang), lang)
        )
        pockets_layout.addWidget(self.pocket_list, 1)

        self.tabs = QTabWidget()
        for widget, key in (
            (selector, "tab_selector"),
            (pockets, "tab_pockets"),
            (bench, "tab_bench"),
            (self.cut_panel, "tab_cuts"),
            (self.exclusion_panel, "tab_exclusions"),
            (tree, "tab_tree"),
        ):
            self.tabs.addTab(widget, tr(key, lang))

        payment = QFormLayout()
        payment.addRow(tr("destination", lang), self.destination)
        payment.addRow(tr("feerate", lang), self.feerate)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addLayout(payment)
        right_layout.addWidget(self.tabs, 1)

        self.split = split = QSplitter()
        split.addWidget(self.table)
        split.addWidget(right)
        split.setStretchFactor(1, 1)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addWidget(self.strip)
        layout.addWidget(self.hint)
        layout.addWidget(self.notice)
        layout.addWidget(split, 1)
        return root

    def tab(self, key: str) -> int:
        """The index of a tab by the key of its title."""
        titles = [self.tabs.tabText(i) for i in range(self.tabs.count())]
        return titles.index(tr(key, self.lang))

    # What is shown

    def _load(self, session: DemoSession) -> None:
        self.session = session
        rows = session.coins()
        self.skipped &= {row.coin for row in rows}
        self.model = CoinTableModel(rows, self.lang, self.skipped)
        self.table.setModel(self.model)
        self.table.resizeColumnsToContents()
        if self.table.columnWidth(GROUP_COLUMN) > ORIGIN_WIDTH:
            self.table.setColumnWidth(GROUP_COLUMN, ORIGIN_WIDTH)
        self._fit_table()
        chosen = self.table.selectionModel()
        chosen.selectionChanged.connect(self._selection_changed)
        chosen.currentChanged.connect(self._current_changed)
        self.height_box.setValue(0)
        self.choices.clear()
        self.selection = None
        self.chosen_option = 0
        self._refresh_maximums()
        self._refresh_pockets()
        self._refresh_exclusions()
        self.cut_panel.refresh()
        self._selection_changed()

    def _feerate_changed(self, *_: object) -> None:
        """What depends on the fee rate: the maximums and the pockets (and
        so the pocket tags of the tree)."""
        self._refresh_maximums()
        self._refresh_pockets()
        self._show_tree()

    def _refresh_maximums(self) -> None:
        """The maximums strip, for the active profile and the fee rate."""
        feerate = self.feerate.value()
        self.strip.show_result(
            self.session.max_spend(ACTIVE, feerate),
            [row.coin for row in self.model.rows],
            self.session.profile_label(ACTIVE),
            feerate,
        )
        self.strip.mark(self.selected_coins())

    def _refresh_pockets(self) -> None:
        """The pockets of the active profile: cards and the list's column.
        The tree's tags come from ``pocket_marks`` when it is drawn."""
        lang = self.lang
        result = self.session.pockets(ACTIVE, self.feerate.value())
        self.pocket_result = result
        self.pocket_marks = {
            coin: (tr("pocket_badge", lang).format(n=i + 1), pocket_colour(i))
            for i, pocket in enumerate(result.pockets)
            for coin in pocket.coins
        }
        self.model.set_pockets(self.pocket_marks)
        apart = [
            apart_line(a.coin, a.rules, a.rounds_left, lang, a.waiting)
            for a in result.apart
        ]
        self.pocket_list.show_pockets(result, apart, lang)
        self.pocket_list.mark(self.selected_coins())

    def _refresh_exclusions(self, *_: object) -> None:
        panel = self.exclusion_panel
        panel.port = self.session.wallet_file.app.wasabi_port
        advice = self.session.exclusions(ACTIVE, panel.chosen_group())
        panel.show_advice(advice, self.session.wallet)
        panel.mark(self.selected_coins())

    def _fit_table(self) -> None:
        """Give the coin list the width of its columns, if the splitter exists."""
        split = getattr(self, "split", None)
        if split is None:
            return
        header = self.table.horizontalHeader().length()
        width = header + self.table.verticalHeader().width() + 24
        total = max(split.width(), width + 400)
        split.setSizes([width, total - width])

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._fit_table()

    # Selection: clicking a group anywhere selects its coins in the list

    def selected_coins(self) -> list[str]:
        return [self.model.rows[r].coin for r in selected_rows(self.table)]

    def select_coins(self, coins: Sequence[str]) -> None:
        """Select these coins in the list (used by the tests, and handy for
        jumping to a coin)."""
        wanted = set(coins)
        rows = [r for r, row in enumerate(self.model.rows) if row.coin in wanted]
        select_rows(self.table, rows)

    def _coins_picked(self, coins: Sequence[str], key: str = "max_selected") -> None:
        """A group was clicked in a tab (a cell, a card, a row): select its
        coins. ``key`` is the sentence that says so."""
        self.select_coins(coins)
        self.say(tr(key, self.lang).format(coins=", ".join(short(c) for c in coins)))

    def _option_picked(self, coins: Sequence[str]) -> None:
        """A selector card: it is also the option a PSBT would be made of."""
        if self.selection is not None:
            for i, p in enumerate(self.selection.proposals):
                if tuple(p.coins) == tuple(coins):
                    self.chosen_option = i
        self._coins_picked(coins)

    def _calls_copied(self) -> None:
        n = len(self.exclusion_panel.calls())
        key = "excl_copied_one" if n == 1 else "excl_copied"
        self.say(tr(key, self.lang).format(n=n))

    def _selection_changed(
        self, selected: QItemSelection | None = None, *_: object
    ) -> None:
        coins = self.selected_coins()
        fresh = sorted({i.row() for i in selected.indexes()}) if selected else []
        current = self._current_coin()
        if fresh:
            self.shown = self.model.rows[fresh[-1]].coin
        elif current in coins:
            self.shown = current
        else:
            self.shown = coins[-1] if coins else None
        self._show_tree()
        self.choices.mark(coins)
        self.strip.mark(coins)
        self.pocket_list.mark(coins)
        self.exclusion_panel.mark(coins)
        self._refresh_bench()

    def _current_changed(self, *_: object) -> None:
        """Qt moves the current row after it selects: the coin clicked last
        is shown once the current row says which it is."""
        coin = self._current_coin()
        if coin is not None and coin != self.shown and coin in self.selected_coins():
            self.shown = coin
            self._show_coin()

    def _current_coin(self) -> str | None:
        index = self.table.currentIndex()
        return self.model.rows[index.row()].coin if index.isValid() else None

    def _show_tree(self) -> None:
        """The tree of the selected coins (the union of their ancestries), and
        the genome of the
        coin shown."""
        coins = self.selected_coins()
        tree = self.session.tree(coins) if coins else None
        self.tree_view.show_tree(tree, self.lang, self.pocket_marks)
        self._show_coin()

    def _show_coin(self) -> None:
        """The genome of the coin shown."""
        coin, lang = self.shown, self.lang
        if coin is None:
            self.genome_title.setText(tr("genome_none", lang))
            self.genome_view.setPlainText(tr("pick_coin", lang))
            return
        self._coin_picked(coin)

    def _coin_picked(self, coin: str) -> None:
        """A coin of the tree (spent ones too), or the one shown: its genome."""
        self.genome_title.setText(tr("genome_of", self.lang).format(coin=short(coin)))
        self.genome_view.setPlainText("\n".join(self.session.genome_text(coin, ACTIVE)))

    # Spending

    def _refresh_bench(self, *_: object) -> None:
        coins = self.selected_coins()
        if not coins:
            self.report = None
            self.bench_view.setPlainText(tr("pick_coins", self.lang))
            return
        destination = self.destination.text().strip() or None
        height = self.height_box.value() or None
        report = self.session.evaluate(coins, height=height, destination=destination)
        self.report = report
        waiting = eval_waiting_line(self.session.wallet_file.wallet, coins, self.lang)
        notes = ([] if waiting is None else [waiting]) + self._pending_notes(coins)
        lines = [*report_lines(report, self.lang), *notes]
        self.bench_view.setPlainText(short_ids("\n".join(lines)))

    def _pending_notes(self, coins: Sequence[str]) -> list[str]:
        """The note of each pending candidate the coins descend from."""
        return [
            tr("pending_note", self.lang).format(
                txid=short(txid), coins=", ".join(short(c) for c in found)
            )
            for txid, found in self.session.pending_ancestry(coins).items()
        ]

    def _run_selector(self) -> None:
        lang = self.lang
        selection = self.session.select(
            self.amount.value(),
            self.feerate.value(),
            ACTIVE,
            self.destination.text().strip() or None,
            exclude=frozenset(self.skipped),
        )
        self.selection = selection
        self.chosen_option = 0
        lines = []
        for coin, rules in sorted(selection.excluded.items()):
            names = ", ".join(sorted(rules))
            left = selection.rounds_left.get(coin)
            if left:
                lines.append(
                    message(
                        "cli_excluded_left", lang, coin=coin, rules=names, rounds=left
                    )
                )
            else:
                lines.append(message("cli_excluded", lang, coin=coin, rules=names))
        if selection.left_out:
            lines.append(left_out_line([short(c) for c in selection.left_out], lang))
        lines += waiting_lines(
            [short(c) for c in selection.waiting], selection.waiting_could_pay, lang
        )
        shown = {c for p in selection.proposals for c in p.coins}
        lines += self._pending_notes(sorted(shown | set(selection.excluded)))
        if not selection.proposals:
            lines.append(
                message(
                    "cli_no_proposal",
                    lang,
                    amount=fmt_number(self.amount.value(), lang),
                    profile=self.session.profile_label(ACTIVE),
                )
            )
        cards = [
            proposal_card(n, p, lang) for n, p in enumerate(selection.proposals, 1)
        ]
        cards += self._cut_cards(selection, lines)
        self.choices.show_cards(lines, cards)
        self.choices.mark(self.selected_coins())

    def _cut_cards(self, selection: Selection, lines: list[str]) -> list[Card]:
        """The roundtrips offered when no option goes out without a block (or, if
        their settings say so, without a strong warning), as ``tgc send``
        does. Adds to ``lines`` the note that announces them and why."""
        wallet = self.session.wallet_file.wallet
        profile = self.session.profile(ACTIVE)
        verdicts = [p.report.verdict for p in selection.proposals]
        if not offers_cut(wallet.settings, profile.base, verdicts):
            return []
        amount = self.amount.value()
        plans = plan_cuts(
            wallet,
            profile,
            amount,
            self.feerate.value(),
            exclude=frozenset(self.skipped),
        )
        if not plans:
            return []
        lines.append(tr("selector_cut_offer", self.lang))
        limit = max_spend(
            wallet,
            profile,
            self.feerate.value(),
            self.destination.text().strip() or None,
            exclude=frozenset(self.skipped),
        )
        best = offered_max(limit, wallet, profile)
        why = needed_line(
            plans[0], wallet.settings, profile.base, amount, best, self.lang
        )
        if why is not None:
            lines.append(why)
        return plan_cards(
            wallet, profile, plans, amount, self.lang, title="selector_cut_title"
        )
