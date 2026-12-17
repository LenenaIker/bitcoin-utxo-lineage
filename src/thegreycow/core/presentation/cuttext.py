"""Readable lines about roundtrips (``Cut`` in the code), shared by
``tgc roundtrip`` and the app."""

from __future__ import annotations

from collections.abc import Sequence

from thegreycow.core.cuts.cutplan import CutPlan, Family
from thegreycow.core.cuts.cuts import (
    DEFAULT_FEES,
    CutQuality,
    CutState,
    CutStatus,
    WeakReason,
    fee_of,
    min_amount,
    min_wait,
    offer,
    tolerance,
)
from thegreycow.core.model.domain import CutKind, CutOffer, Settings
from thegreycow.core.presentation.explain import (
    blocks_text,
    coins_text,
    fmt_number,
    message,
)
from thegreycow.core.privacy.evaluate import Report
from thegreycow.core.privacy.verdict import Verdict


def _height(height: int | None, lang: str) -> str:
    if height is None:
        return message("cli_cut_unconfirmed", lang)
    return message("cli_cut_height", lang, height=height)


def quality_text(st: CutStatus, settings: Settings, lang: str) -> list[str]:
    """What the quality of a roundtrip means, one sentence each."""
    cid = st.cut.id
    if st.quality is CutQuality.STRONG:
        return [message("cut_strong", lang, cut=cid)]
    if st.quality is CutQuality.PENDING:
        return [message("cut_pending", lang, cut=cid)]
    if st.quality is CutQuality.ORPHAN:
        return [message("cut_orphan", lang, cut=cid)]
    lines = []
    if WeakReason.SOON in st.reasons:
        assert st.wait is not None
        lines.append(
            message(
                "cut_weak_soon",
                lang,
                cut=cid,
                wait=blocks_text(st.wait, lang),
                min=fmt_number(min_wait(settings), lang),
            )
        )
    if WeakReason.AMOUNT in st.reasons:
        pct = fmt_number(tolerance(settings) * 100, lang, 1)
        for tx, coin in st.matches:
            lines.append(
                message("cut_weak_amount", lang, cut=cid, tx=tx, coin=coin, pct=pct)
            )
    return lines


def status_lines(
    st: CutStatus, settings: Settings, amounts: dict[str, int], lang: str
) -> list[str]:
    """A roundtrip: its state, what went out and came back, and what it means.
    ``amounts`` gives the value of each coin to send."""
    cut = st.cut
    lines = [
        message(
            "cli_cut_line",
            lang,
            id=cut.id,
            kind=cut.kind.value,
            state=message(f"cut_state_{st.state.value}", lang),
        )
    ]
    lines += [message("cli_cut_address_line", lang, address=a) for a in cut.addresses]
    for coin in st.unspent_sent:
        amount = fmt_number(amounts.get(coin, 0), lang)
        lines.append(message("cli_cut_planned_line", lang, coin=coin, amount=amount))
    for o in st.outgoing:
        lines.append(
            message(
                "cli_cut_sent_line",
                lang,
                coin=o.coin,
                paid=fmt_number(o.paid, lang),
                tx=o.tx,
                height=_height(o.height, lang),
            )
        )
    for r in st.returning:
        lines.append(
            message(
                "cli_cut_back_line",
                lang,
                coins=", ".join(r.coins),
                amount=fmt_number(r.amount, lang),
                tx=r.tx,
                height=_height(r.height, lang),
            )
        )
    lines += [f"  {t}" for t in quality_text(st, settings, lang)]
    open_now = st.state is CutState.OPEN or st.quality is CutQuality.PENDING
    if open_now:
        lines.append(f"  {message('cut_hot_wallet', lang, cut=cut.id)}")
    return lines


def _limit_text(settings: Settings, profile_base: str, lang: str) -> str:
    """The point where a roundtrip is offered: before a block or, if the
    settings say so, before a strong warning."""
    serious = offer(settings, profile_base) is CutOffer.SERIOUS
    key = "cli_planned_without_serious" if serious else "cli_planned_without_block"
    return message(key, lang)


def not_needed_line(
    settings: Settings, profile_base: str, amount: int, best: int, lang: str
) -> str | None:
    """The note that no roundtrip is needed to pay ``amount`` when ``best`` (what
    can be paid before one is offered, ``cutplan.offered_max``) covers it."""
    if best < amount:
        return None
    return message(
        "cli_cut_plan_not_needed",
        lang,
        amount=fmt_number(amount, lang),
        best=fmt_number(best, lang),
        what=_limit_text(settings, profile_base, lang),
    )


def needed_line(
    plan: CutPlan,
    settings: Settings,
    profile_base: str,
    amount: int,
    best: int,
    lang: str,
) -> str | None:
    """Why ``plan`` is proposed: the payment, what fits without a roundtrip
    (``best``, from ``cutplan.offered_max``) and what the plan costs. None when
    ``best`` covers ``amount`` (``not_needed_line`` says so)."""
    if best >= amount:
        return None
    return message(
        "cli_cut_plan_needed",
        lang,
        amount=fmt_number(amount, lang),
        best=fmt_number(best, lang),
        what=_limit_text(settings, profile_base, lang),
        cost=fmt_number(plan.cost, lang),
        pct=_cost_share(plan, lang),
    )


def _cost_share(plan: CutPlan, lang: str) -> str:
    """Cost of ``plan`` as a percentage of what it sends."""
    return fmt_number(100 * plan.cost / plan.sent, lang, 1) if plan.sent else "0"


def plan_lines(plan: CutPlan, amount: int, report: Report, lang: str) -> list[str]:
    """Lines of a roundtrip plan to pay ``amount``: each coin with its mining
    and service fees and what comes back, the totals, and the warnings of
    ``report``."""
    lines = [
        message(
            "cli_cut_plan_header",
            lang,
            amount=fmt_number(amount, lang),
            n=coins_text(len(plan.legs), lang),
            kind=plan.kind.value,
        )
    ]
    for leg in plan.legs:
        lines.append(
            message(
                "cli_cut_plan_leg",
                lang,
                coin=leg.coin,
                amount=fmt_number(leg.amount, lang),
                mining=fmt_number(leg.mining, lang),
                service=fmt_number(leg.service, lang),
                back=fmt_number(leg.back, lang),
            )
        )
    lines.append(
        message(
            "cli_cut_plan_total",
            lang,
            sent=fmt_number(plan.sent, lang),
            cost=fmt_number(plan.cost, lang),
            pct=_cost_share(plan, lang),
            back=fmt_number(plan.back, lang),
        )
    )
    shown = [
        text
        for f, text in zip(report.findings, report.explanations, strict=False)
        if f.verdict > Verdict.PERMIT
    ]
    lines += [message("cli_cut_plan_warning", lang, text=t) for t in shown]
    return lines


def family_lines(fams: Sequence[Family], lang: str, limit: int = 5) -> list[str]:
    """Lines about the families, the rounds behind what the wallet holds, with their
    coins and share; at most ``limit``."""
    if not fams:
        return []
    lines = [message("cli_cut_families", lang)]
    for fam in fams[:limit]:
        lines.append(
            message(
                "cli_cut_family",
                lang,
                round=fam.round,
                n=coins_text(len(fam.coins), lang),
                value=fmt_number(fam.value, lang),
                pct=fmt_number(100 * fam.share, lang, 1),
            )
        )
    return lines


def settings_lines(settings: Settings, profile_base: str, lang: str) -> list[str]:
    """Lines of ``tgc roundtrip config``: its settings, defaults filled in, and
    the service fee of each kind of roundtrip."""
    planned = settings.planned_payment
    lines = [
        message(
            "cli_cut_settings",
            lang,
            wait=blocks_text(min_wait(settings), lang),
            tol=fmt_number(tolerance(settings) * 100, lang, 1),
            min=fmt_number(min_amount(settings), lang),
            offer=message(f"cut_offer_{offer(settings, profile_base).value}", lang),
            planned=(
                message("cli_cut_none_planned", lang)
                if planned is None
                else f"{fmt_number(planned, lang)} sats"
            ),
        )
    ]
    lines.append(message("cli_cut_fees", lang))
    for kind in CutKind:
        fee = fee_of(settings, kind)
        default = fee == DEFAULT_FEES[kind] and kind not in settings.cut_fees
        lines.append(
            message(
                "cli_cut_fee_line",
                lang,
                kind=message(f"cut_kind_{kind.value}", lang),
                rate=fmt_number(fee.rate * 100, lang, 2),
                fixed=fmt_number(fee.fixed, lang),
                default=message("cli_cut_default", lang) if default else "",
            )
        )
    return lines
