"""The "Exclusiones" tab: which
coins to exclude in Wasabi before the next round, why, and the RPC calls
to do it, ready to copy. TheGreyCow never runs them."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Signal
from PySide6.QtGui import QBrush, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from thegreycow.core import (
    GROUP_NAMES,
    ExclusionAdvice,
    Group,
    Wallet,
    coin_label,
    fmt_number,
    message,
    outpoint,
)
from thegreycow.gui.colours import HARD_EXCLUSION, SOFT_EXCLUSION, tint
from thegreycow.gui.common import InfoRow, select_rows, selected_rows, short, short_ids
from thegreycow.gui.strings import tr
from thegreycow.wasabi_rpc import DEFAULT_PORT, curl_lines

COLUMNS = (
    "col_coin",
    "col_amount",
    "excl_col_label",
    "excl_col_rule",
    "excl_col_reason",
)


class ExclusionPanel(QWidget):
    """Emits ``picked`` with coins to select in the list."""

    picked = Signal(tuple)
    changed = Signal()

    def __init__(self, lang: str) -> None:
        super().__init__()
        self.lang = lang
        self.advice: ExclusionAdvice | None = None
        self.wallet: Wallet | None = None
        self.rows: list[str] = []
        self.port = DEFAULT_PORT
        """Wasabi's JSON-RPC port, from the wallet's settings."""
        self.group = QComboBox()
        self.group.addItem(tr("excl_group_auto", lang), None)
        for g in (Group.IDENTIFIED, Group.FINANCIAL_TRAIL, Group.UNTRACED):
            self.group.addItem(GROUP_NAMES[g][lang], int(g))
        self.wasabi_wallet = QLineEdit()
        self.wasabi_wallet.setPlaceholderText(tr("excl_wallet_hint", lang))
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.keep = QLabel()
        self.keep.setWordWrap(True)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([tr(k, lang) for k in COLUMNS])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setWordWrap(True)
        header = self.table.horizontalHeader()
        for col in range(len(COLUMNS) - 1):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(len(COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)
        self.table.cellClicked.connect(self._clicked)
        self.copy = QPushButton(tr("excl_copy", lang))
        self.copy.clicked.connect(self.copy_calls)
        self.select_keep = QPushButton(tr("excl_select_keep", lang))
        self.select_keep.clicked.connect(self._select_keep)
        self.group.currentIndexChanged.connect(lambda _: self.changed.emit())

        form = QFormLayout()
        form.addRow(tr("excl_group", lang), self.group)
        form.addRow(tr("excl_wallet", lang), self.wasabi_wallet)
        # One under the other: side by side they widen the whole right pane
        # and squeeze the coin list.
        buttons = QVBoxLayout()
        buttons.addWidget(self.select_keep)
        buttons.addWidget(self.copy)
        about = InfoRow(tr("excl_short", lang), tr("excl_about", lang), lang)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(about)
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.keep)
        layout.addLayout(buttons)

    def chosen_group(self) -> Group | None:
        data = self.group.currentData()
        return None if data is None else Group(int(data))

    def show_advice(self, advice: ExclusionAdvice, wallet: Wallet) -> None:
        lang = self.lang
        self.advice, self.wallet = advice, wallet
        if advice.group is None:
            self.summary.setText(message("cli_excl_none_group", lang))
        else:
            key = "cli_excl_group_chosen" if advice.chosen else "cli_excl_group"
            self.summary.setText(
                message(key, lang, group=GROUP_NAMES[advice.group][lang])
            )
        items = [*advice.hard, *advice.soft]
        self.rows = [e.coin for e in items]
        self.table.setRowCount(len(items))
        outputs = wallet.outputs()
        for r, e in enumerate(items):
            values = (
                short(e.coin),
                fmt_number(outputs[e.coin][1].amount, lang),
                coin_label(wallet, e.coin),
                e.rule if e.hard else tr("excl_soft", lang),
                short_ids(e.reason),
            )
            colour = QBrush(tint(HARD_EXCLUSION if e.hard else SOFT_EXCLUSION))
            for c, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setBackground(colour)
                if c == 0:
                    txid, n = outpoint(wallet, e.coin)
                    item.setToolTip(f"{txid}:{n}")
                self.table.setItem(r, c, item)
        self.table.resizeRowsToContents()
        if advice.keep_soft:
            self.keep.setText(
                message(
                    "cli_excl_keep",
                    lang,
                    coins=", ".join(short(c) for c in advice.keep_soft),
                )
            )
        else:
            self.keep.setText(message("cli_excl_keep_none", lang))
        self.copy.setEnabled(bool(items))
        self.select_keep.setEnabled(bool(advice.keep_soft))

    def mark(self, coins: Sequence[str]) -> None:
        """Select the rows of the coins selected in the list, and only
        those: a different selection there clears a row clicked here."""
        wanted = set(coins)
        select_rows(self.table, [r for r, c in enumerate(self.rows) if c in wanted])

    def marked(self) -> list[str]:
        """Coins of the selected rows (for the tests)."""
        return [self.rows[r] for r in selected_rows(self.table)]

    def calls(self) -> list[str]:
        """The RPC calls for every coin in the table (hard, then soft)."""
        if self.advice is None or self.wallet is None:
            return []
        wallet = self.wallet
        points = [outpoint(wallet, coin) for coin in self.rows]
        return curl_lines(points, self.wasabi_wallet.text().strip() or None, self.port)

    def copy_calls(self) -> None:
        clipboard = QGuiApplication.clipboard()
        clipboard.setText("\n".join(self.calls()))

    def _clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self.rows):
            self.picked.emit((self.rows[row],))

    def _select_keep(self) -> None:
        if self.advice is not None and self.advice.keep_soft:
            self.picked.emit(self.advice.keep_soft)
