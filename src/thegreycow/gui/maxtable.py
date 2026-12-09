"""The maximums strip, above the coin list: the wallet's sums and the three
answers of ``max_spend`` for the active profile, which turns the maximums
tab into this strip.

From left to right: total balance, spendable in several transactions, and
the most in one transaction without a block, without a serious warning and
without any warning. Each figure says how many coins it uses, its tooltip
gives the verdict and its reasons, and clicking it selects its coins in the
list.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget

from thegreycow.core import MaxResult, MaxSpend, fmt_number, message, verdict_name
from thegreycow.gui.common import InfoButton, bullet
from thegreycow.gui.strings import tr

ROWS = (
    "max_total",
    "max_spendable",
    "max_no_block",
    "max_no_serious",
    "max_no_warning",
)


@dataclass(frozen=True)
class Cell:
    amount: int | None
    """None: nothing can be sent under this condition."""
    coins: tuple[str, ...]
    tip: str


def cells(result: MaxSpend, coins: Sequence[str], lang: str) -> list[Cell]:
    """The five figures, in the order of ``ROWS``."""
    waiting = set(result.waiting)
    spendable = tuple(c for c in coins if c not in result.excluded and c not in waiting)
    left_out = ", ".join(sorted(result.excluded)) or tr("max_none_left_out", lang)
    tip = tr("max_spendable_tip", lang).format(coins=left_out)
    if waiting:
        tip += " " + message("cli_waiting", lang, coins=", ".join(result.waiting))
    out = [
        Cell(result.total, tuple(coins), tr("max_total_tip", lang)),
        Cell(result.spendable, spendable, tip),
    ]
    for answer in (result.no_block, result.no_serious, result.no_warning):
        out.append(_answer(answer, lang))
    return out


def _answer(r: MaxResult | None, lang: str) -> Cell:
    if r is None:
        return Cell(None, (), tr("max_nothing_tip", lang))
    lines = [
        tr("max_answer_tip", lang).format(
            coins=", ".join(r.coins),
            fee=fmt_number(r.fee, lang),
            verdict=verdict_name(r.report, lang),
        ),
        *(bullet(line) for line in r.report.explanations),
    ]
    if r.unconfirmed:
        lines.append(tr("max_unconfirmed", lang).format(coins=", ".join(r.unconfirmed)))
    return Cell(r.amount, r.coins, "\n".join(lines))


class MaxStrip(QWidget):
    """Emits ``picked`` with the coins of the figure clicked."""

    picked = Signal(tuple)

    def __init__(self, lang: str) -> None:
        super().__init__()
        self.lang = lang
        self.cells: list[Cell] = []
        self.title = QLabel()
        self.info = InfoButton(tr("strip_tip", lang), lang)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.title)
        layout.addWidget(self.info)
        self.buttons: list[QToolButton] = []
        for i in range(len(ROWS)):
            button = QToolButton()
            button.setAutoRaise(True)
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(lambda _=False, i=i: self._clicked(i))
            layout.addWidget(button)
            self.buttons.append(button)
        layout.addStretch(1)

    def show_result(
        self, result: MaxSpend, coins: Sequence[str], profile: str, feerate: float
    ) -> None:
        lang = self.lang
        self.title.setText(
            tr("strip_title", lang).format(
                profile=profile, feerate=fmt_number(feerate, lang, 1)
            )
        )
        self.cells = cells(result, coins, lang)
        for key, cell, button in zip(ROWS, self.cells, self.buttons, strict=True):
            text = self.cell_text(key, cell)
            button.setText(text)
            button.setAccessibleName(text)
            button.setToolTip(f"{tr(key, lang)}.\n{cell.tip}")
            button.setEnabled(bool(cell.coins))

    def cell_text(self, key: str, cell: Cell) -> str:
        lang = self.lang
        name = tr(f"strip_{key.removeprefix('max_')}", lang)
        if cell.amount is None:
            return f"{name}: {tr('header_nothing', lang)}"
        amount = fmt_number(cell.amount, lang)
        return f"{name}: {amount} ({len(cell.coins)})"

    def cell(self, row: str) -> Cell:
        return self.cells[ROWS.index(row)]

    def mark(self, coins: Sequence[str]) -> None:
        """Check the figures whose coins are exactly these, as the selector
        marks its cards: a different selection in the list clears them."""
        wanted = set(coins)
        for cell, button in zip(self.cells, self.buttons, strict=True):
            button.setChecked(bool(wanted) and set(cell.coins) == wanted)

    def marked(self) -> list[str]:
        """The rows of the checked figures (for the tests)."""
        return [k for k, b in zip(ROWS, self.buttons, strict=True) if b.isChecked()]

    def _clicked(self, index: int) -> None:
        coins = self.cells[index].coins
        if coins:
            self.picked.emit(coins)
