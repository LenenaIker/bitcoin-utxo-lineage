"""The "Roundtrips" tab: the roundtrips (``Cut`` in the code) of the
wallet with their state and quality, the plan for an amount, the families
behind what the wallet holds and their settings. Sending is done with
``tgc roundtrip send``. Each roundtrip and each plan (one per traceability group that
can pay the amount, best first) is a card, as the options of a payment:
clicking it selects its coins in the list."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from thegreycow.core import (
    DEFAULT_LONG_TERM_FEERATE,
    GROUP_NAMES,
    CutKind,
    CutOffer,
    CutPlan,
    CutStatus,
    Profile,
    Report,
    Wallet,
    cut_offer,
    cut_statuses,
    evaluate_cut,
    families,
    family_lines,
    fmt_number,
    max_without_cut,
    message,
    needed_line,
    not_needed_line,
    plan_cuts,
    plan_lines,
    settings_lines,
    status_lines,
    verdict_name,
)
from thegreycow.gui.choices import Card, CardList
from thegreycow.gui.colours import BLOCK_COLOUR, QUALITY_COLOURS, VERDICT_COLOURS
from thegreycow.gui.common import InfoRow, bullet
from thegreycow.gui.strings import tr


def cut_card(st: CutStatus, wallet: Wallet, amounts: dict[str, int], lang: str) -> Card:
    """One cut: its state, what went out and came back and what it means.
    Clicking it selects what is still to send and the returns."""
    title, *lines = status_lines(st, wallet.settings, amounts, lang)
    coins = [*st.unspent_sent, *st.cut.returns]
    return Card(
        coins,
        title,
        [bullet(line) for line in lines],
        QUALITY_COLOURS.get(st.quality, BLOCK_COLOUR),
        tr("cuts_card_hint", lang),
    )


def plan_card(
    n: int,
    plan: CutPlan,
    amount: int,
    report: Report,
    lang: str,
    title: str = "cuts_option_title",
) -> Card:
    """One plan: the coins to cut, what each costs and what comes back.
    ``title`` is the key of its heading (the Selector numbers them apart
    from its options)."""
    head, *lines = plan_lines(plan, amount, report, lang)
    title = tr(title, lang).format(
        n=n,
        group=GROUP_NAMES[plan.group][lang],
        verdict=verdict_name(report, lang),
    )
    return Card(
        plan.coins,
        title,
        [head.rstrip(":"), *(bullet(line) for line in lines)],
        VERDICT_COLOURS.get(report.verdict, BLOCK_COLOUR),
        tr("cuts_plan_hint", lang),
    )


def plan_cards(
    wallet: Wallet,
    profile: Profile,
    plans: list[CutPlan],
    amount: int,
    lang: str,
    title: str = "cuts_option_title",
) -> list[Card]:
    """One card per plan, each with the verdict of spending its coins."""
    return [
        plan_card(
            n,
            plan,
            amount,
            evaluate_cut(wallet, plan.coins, profile, lang=lang),
            lang,
            title,
        )
        for n, plan in enumerate(plans, 1)
    ]


def _section(title: str, *widgets: QWidget) -> QWidget:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 4, 0, 0)
    heading = QLabel(title)
    heading.setStyleSheet("font-weight: bold;")
    layout.addWidget(heading)
    for widget in widgets:
        layout.addWidget(widget)
    return box


class CutPanel(QWidget):
    """Three parts: what to cut for the planned large payment, the cuts
    already made and a planner for any amount. Emits ``picked`` with the
    coins of the card clicked."""

    picked = Signal(tuple)

    def __init__(self, lang: str) -> None:
        super().__init__()
        self.lang = lang
        self.plans: list[CutPlan] = []
        self.advised: list[CutPlan] = []
        self._source: Callable[[], tuple[Wallet, Profile]] | None = None
        self._feerate: Callable[[], float] = lambda: 2.0
        about = InfoRow(tr("cuts_short", lang), tr("cuts_about", lang), lang)
        self.advice = CardList()
        self.advice.picked.connect(self.picked.emit)
        self.overview = CardList()
        self.overview.picked.connect(self.picked.emit)
        self.amount = QSpinBox()
        self.amount.setRange(1, 2_100_000_000)
        self.amount.setValue(1_000_000)
        self.amount.setSuffix(" sats")
        self.kind = QComboBox()
        for kind in CutKind:
            self.kind.addItem(kind.value, kind.value)
        self.plan_button = QPushButton(tr("cuts_plan", lang))
        self.plan_button.clicked.connect(self.make_plan)
        self.plan_view = CardList()
        self.plan_view.picked.connect(self.picked.emit)
        form_box = QWidget()
        form = QFormLayout(form_box)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow(tr("cuts_amount", lang), self.amount)
        form.addRow(tr("cuts_kind", lang), self.kind)
        parts = QSplitter(Qt.Orientation.Vertical)
        parts.setChildrenCollapsible(False)
        parts.addWidget(_section(tr("cuts_reco_title", lang), self.advice))
        parts.addWidget(_section(tr("cuts_track_title", lang), self.overview))
        parts.addWidget(
            _section(
                tr("cuts_try_title", lang), form_box, self.plan_button, self.plan_view
            )
        )
        layout = QVBoxLayout(self)
        layout.addWidget(about)
        layout.addWidget(parts, 1)

    @property
    def plan(self) -> CutPlan | None:
        """The best of the last plans."""
        return self.plans[0] if self.plans else None

    def bind(
        self,
        source: Callable[[], tuple[Wallet, Profile]],
        feerate: Callable[[], float],
    ) -> None:
        """Where the wallet, the active profile and the fee rate come from."""
        self._source = source
        self._feerate = feerate

    def refresh(self) -> None:
        if self._source is None:
            return
        wallet, profile = self._source()
        lang = self.lang
        amounts = {c: o.amount for c, (_tx, o) in wallet.outputs().items()}
        statuses = cut_statuses(wallet)
        cards = [cut_card(st, wallet, amounts, lang) for st in statuses.values()]
        notes = [] if cards else [message("cli_cut_none", lang)]
        after = [
            *family_lines(families(wallet), lang),
            *settings_lines(wallet.settings, profile.base, lang),
        ]
        self.overview.show_cards(notes, cards, after)
        self._advise(wallet, profile)

    def _advise(self, wallet: Wallet, profile: Profile) -> None:
        """The planned large payment, as ``tgc sync`` warns of it: when it
        no longer fits, the plans that free it, at the long-term rate."""
        lang = self.lang
        self.advised = []
        planned = wallet.settings.planned_payment
        if not planned:
            self.advice.show_cards([tr("cuts_reco_unset", lang)], [])
            return
        feerate = wallet.settings.long_term_feerate or DEFAULT_LONG_TERM_FEERATE
        best = max_without_cut(wallet, profile, feerate)
        serious = cut_offer(wallet.settings, profile.base) is CutOffer.SERIOUS
        what = message(
            "cli_planned_without_serious" if serious else "cli_planned_without_block",
            lang,
        )
        figures = {
            "planned": fmt_number(planned, lang),
            "best": fmt_number(best, lang),
            "what": what,
        }
        if best >= planned:
            self.advice.show_cards([tr("cuts_reco_fits", lang).format(**figures)], [])
            return
        head = tr("cuts_reco_needed", lang).format(
            **figures, feerate=fmt_number(feerate, lang, 1)
        )
        self.advised = plan_cuts(wallet, profile, planned, feerate)
        if not self.advised:
            none = message("cli_cut_plan_none", lang, amount=figures["planned"])
            self.advice.show_cards([head, none], [])
            return
        cards = plan_cards(wallet, profile, self.advised, planned, lang)
        cost = tr("cuts_reco_cost", lang).format(
            cost=fmt_number(self.advised[0].cost, lang)
        )
        self.advice.show_cards(
            [head, cost], cards, [message("cli_cut_plan_hint", lang)]
        )

    def make_plan(self) -> None:
        if self._source is None:
            return
        wallet, profile = self._source()
        lang = self.lang
        amount = self.amount.value()
        feerate = self._feerate()
        kind = CutKind(self.kind.currentData())
        self.plans = plan_cuts(wallet, profile, amount, feerate, kind)
        best = max_without_cut(wallet, profile, feerate)
        note = not_needed_line(wallet.settings, profile.base, amount, best, lang)
        notes = [] if note is None else [note]
        if not self.plans:
            none = message("cli_cut_plan_none", lang, amount=fmt_number(amount, lang))
            self.plan_view.show_cards([*notes, none], [])
            return
        why = needed_line(
            self.plans[0], wallet.settings, profile.base, amount, best, lang
        )
        if why is not None:
            notes.append(why)
        cards = plan_cards(wallet, profile, self.plans, amount, lang)
        self.plan_view.show_cards(notes, cards, [message("cli_cut_plan_hint", lang)])
