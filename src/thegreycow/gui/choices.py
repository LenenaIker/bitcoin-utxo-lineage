"""Clickable cards: the selector's options and
the pockets.

Each card holds the coins it speaks of, so it is clear which line belongs
to which option or pocket. Clicking a card selects its coins in the list.
The sentences come from the core, as in ``tgc send`` and ``tgc pockets``.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from thegreycow.core import (
    Pockets,
    Proposal,
    fmt_number,
    message,
    pocket_detail,
    verdict_name,
)
from thegreycow.gui.colours import BLOCK_COLOUR, VERDICT_COLOURS, pocket_colour
from thegreycow.gui.common import bullet, short_ids
from thegreycow.gui.strings import tr

PICK_KEYS = (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter)


class Card(QFrame):
    """A block of lines about some coins. Emits ``picked`` with them when
    clicked, or when it has the focus (Tab) and Space or Enter is pressed."""

    picked = Signal(tuple)

    def __init__(
        self,
        coins: Sequence[str],
        title: str,
        lines: Sequence[str],
        colour: str,
        tip: str,
    ) -> None:
        super().__init__()
        self.coins = tuple(coins)
        self.colour = colour
        self.setObjectName("card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(tip)
        self.setAccessibleName(title)
        self.setAccessibleDescription(tip)
        layout = QVBoxLayout(self)
        layout.setSpacing(4)
        heading = QLabel(title)
        heading.setWordWrap(True)
        heading.setStyleSheet("font-weight: bold;")
        layout.addWidget(heading)
        for line in lines:
            layout.addWidget(_wrapped(line))
        self.set_chosen(False)

    def set_chosen(self, chosen: bool) -> None:
        self.chosen = chosen
        width = 3 if chosen else 1
        background = "palette(highlight)" if chosen else "palette(base)"
        text = "palette(highlighted-text)" if chosen else "palette(text)"
        self.setStyleSheet(
            f"#card {{ border: {width}px solid palette(mid);"
            f" border-left: 6px solid {self.colour}; border-radius: 6px;"
            f" background: {background}; }}"
            " #card:focus { border-color: palette(highlight); }"
            f" #card QLabel {{ color: {text}; background: transparent; }}"
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(self.coins)
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in PICK_KEYS:
            self.picked.emit(self.coins)
        else:
            super().keyPressEvent(event)


def proposal_card(n: int, proposal: Proposal, lang: str) -> Card:
    fees = proposal.fees
    cost = message(
        "cli_proposal_cost",
        lang,
        total=fmt_number(proposal.total, lang),
        privacy=fmt_number(proposal.privacy_sats, lang),
        bits=fmt_number(proposal.report.bits, lang, 2),
        fee=fmt_number(fees.fee, lang),
        change=fmt_number(fees.change, lang),
        change_cost=fmt_number(fees.change_cost, lang),
        verdict=verdict_name(proposal.report, lang),
    ).strip()
    coins = tr("option_coins", lang).format(
        count=len(proposal.coins), coins=", ".join(proposal.coins)
    )
    return Card(
        proposal.coins,
        tr("option_title", lang).format(
            n=n, verdict=verdict_name(proposal.report, lang)
        ),
        [coins, cost, *(bullet(line) for line in proposal.report.explanations)],
        VERDICT_COLOURS.get(proposal.report.verdict, BLOCK_COLOUR),
        tr("option_hint", lang),
    )


class CardList(QScrollArea):
    """Optional notes, then the cards. ``mark`` highlights the cards whose
    coins are exactly the selected ones."""

    picked = Signal(tuple)

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.cards: list[Card] = []
        self.notes: list[str] = []
        self.show_cards([], [])

    def show_cards(
        self, notes: Sequence[str], cards: Sequence[Card], after: Sequence[str] = ()
    ) -> None:
        body = QWidget()
        layout = QVBoxLayout(body)
        self.notes = [*notes, *after]
        if notes:
            layout.addWidget(_notes_box(notes))
        self.cards = list(cards)
        for card in self.cards:
            card.picked.connect(self._picked)
            layout.addWidget(card)
        if after:
            layout.addWidget(_notes_box(after))
        layout.addStretch(1)
        self.setWidget(body)

    def clear(self) -> None:
        self.show_cards([], [])

    def _picked(self, coins: tuple[str, ...]) -> None:
        self.mark(coins)
        self.picked.emit(coins)

    def mark(self, coins: Sequence[str]) -> None:
        wanted = set(coins)
        for card in self.cards:
            card.set_chosen(set(card.coins) == wanted)

    def text(self) -> str:
        """Everything shown, as plain text (for the tests)."""
        lines = list(self.notes)
        for card in self.cards:
            lines.extend(label.text() for label in card.findChildren(QLabel))
        return "\n".join(lines)


class PocketList(CardList):
    """One card per pocket, bordered in its colour, then the coins apart."""

    def show_pockets(self, result: Pockets, apart: Sequence[str], lang: str) -> None:
        cards = []
        for i, pocket in enumerate(result.pockets):
            title, *lines = pocket_detail(i + 1, pocket, lang)
            cards.append(
                Card(
                    pocket.coins,
                    title,
                    [bullet(line) for line in lines],
                    pocket_colour(i),
                    tr("pocket_hint", lang),
                )
            )
        notes = [] if result.pockets else [tr("pockets_none", lang)]
        self.show_cards(notes, cards, apart)


def _notes_box(lines: Sequence[str]) -> QFrame:
    box = QFrame()
    box.setObjectName("notes")
    box.setStyleSheet("#notes { border: 1px dashed palette(mid); border-radius: 6px; }")
    inner = QVBoxLayout(box)
    for line in lines:
        inner.addWidget(_wrapped(line))
    return box


def _wrapped(text: str) -> QLabel:
    label = QLabel(short_ids(text))
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return label
