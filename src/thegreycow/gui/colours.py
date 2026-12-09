"""The colours that mean something: traceability groups, verdicts, pockets,
cut quality, exclusions and the kinds of coin in the tree.

They are all here so the same reading has the same colour everywhere.
Backgrounds are a ``tint``: the colour blended with the theme's base, so
the theme's own text colour stays readable in light and dark mode."""

from __future__ import annotations

from PySide6.QtGui import QColor, QGuiApplication, QPalette

from thegreycow.core import CutQuality, NodeKind, Verdict

GREEN = "#2e7d32"
YELLOW = "#f9a825"
ORANGE = "#ef6c00"
RED = "#c62828"
BLUE = "#1565c0"
GREY = "#9e9e9e"

GROUP_COLOURS = {0: GREEN, 1: YELLOW, 2: BLUE}
"""By group: untraced, financial trail, identified."""

VERDICT_COLOURS = {
    Verdict.PERMIT: GREEN,
    Verdict.INFO: GREEN,
    Verdict.WARNING: YELLOW,
    Verdict.STRONG_WARNING: ORANGE,
    Verdict.RECOMMENDATION: ORANGE,
}
BLOCK_COLOUR = RED

QUALITY_COLOURS = {
    CutQuality.STRONG: GREEN,
    CutQuality.WEAK: ORANGE,
    CutQuality.PENDING: YELLOW,
    CutQuality.NONE: GREY,
    CutQuality.ORPHAN: RED,
}
"""A cut's card: green when the return no longer keeps the ancestry,
orange when it does, yellow while unconfirmed, grey while nothing came
back."""

HARD_EXCLUSION = RED
SOFT_EXCLUSION = YELLOW

NODE_COLOURS = {
    NodeKind.DEPOSIT: BLUE,
    NodeKind.MIXED: GREEN,
    NodeKind.TOXIC: RED,
    NodeKind.OTHER: GREY,
}

SHARED_COLOUR = "#ad1457"
"""The tree's outline of an ancestor that several selected coins share. Not
a verdict: coins of one deposit may be joined; it only shows the kinship."""

POCKET_COLOURS = (
    "#1f77b4",
    "#ff7f0e",
    "#2ca02c",
    "#9467bd",
    "#8c564b",
    "#e377c2",
    "#17becf",
    "#bcbd22",
)
"""One colour per pocket, in the list, the tree and the cards, always under
white text. After eight they repeat; the pocket's number tells them apart."""


def pocket_colour(index: int) -> str:
    return POCKET_COLOURS[index % len(POCKET_COLOURS)]


def theme(role: QPalette.ColorRole) -> QColor:
    return QGuiApplication.palette().color(role)


def tint(colour: str, strength: float = 0.25) -> QColor:
    """``colour`` laid thinly over the theme's base: a light shade in light
    mode, a dark one in dark mode."""
    top, base = QColor(colour), theme(QPalette.ColorRole.Base)
    return QColor(
        round(base.red() + (top.red() - base.red()) * strength),
        round(base.green() + (top.green() - base.green()) * strength),
        round(base.blue() + (top.blue() - base.blue()) * strength),
    )
