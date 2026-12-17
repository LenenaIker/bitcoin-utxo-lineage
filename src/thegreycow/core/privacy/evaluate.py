"""Evaluation of a coin combination: verdict, rules, bits and explanations.

The overall verdict is the most severe of the findings and of the severity
that follows from the measured privacy cost. Findings marked ``by_bits``
are raised to that severity as well. Every finding above
PERMIT gets one sentence, followed by the biggest loss of possible origins.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from thegreycow.core.cuts.cuts import find, sent_in
from thegreycow.core.model.domain import Wallet
from thegreycow.core.presentation.explain import (
    DEFAULT_LANG,
    describe,
    describe_coinjoin,
    describe_cost,
    describe_cut,
    describe_leak,
)
from thegreycow.core.privacy.anonset import AnonsetEngine, engine_for
from thegreycow.core.privacy.cost import PrivacyCost, privacy_cost
from thegreycow.core.privacy.params import Profile
from thegreycow.core.privacy.verdict import Verdict, severity_from_bits
from thegreycow.core.rules import (
    COST_RULES,
    SPEND_RULES,
    Context,
    Finding,
    RuleId,
    coinjoin_findings,
)
from thegreycow.core.rules.cut import cut_findings

__all__ = ["Report", "Verdict", "evaluate_coinjoin", "evaluate_cut", "evaluate_spend"]


@dataclass(frozen=True)
class Report:
    """The verdict of spending some coins together: the rules that fired, the privacy
    cost in bits and sats, and one explanation per finding."""

    verdict: Verdict
    rules: frozenset[RuleId]
    """Rules that produced a finding above PERMIT."""
    bits: float
    """Privacy cost in bits: the worst observer."""
    bits_per_observer: Mapping[str, float] = field(default_factory=dict)
    sats: float = 0.0
    explanations: tuple[str, ...] = ()
    findings: tuple[Finding, ...] = ()
    cost: PrivacyCost | None = None


def evaluate_spend(
    wallet: Wallet,
    coins: Sequence[str],
    profile: Profile,
    *,
    height: int | None = None,
    destination: str | None = None,
    engine: AnonsetEngine | None = None,
    lang: str = DEFAULT_LANG,
    explain: bool = True,
) -> Report:
    """Evaluate spending ``coins`` together in one transaction. With
    ``explain`` False the report has no sentences (the Selector compares
    thousands of sets and explains only the ones it proposes)."""
    ctx = _context(wallet, coins, profile, engine, height, destination)
    findings = [f for rule in SPEND_RULES for f in rule(ctx)]
    cost = privacy_cost(ctx.engine, ctx.coins, sum(f.bits for f in findings))
    findings += [f for rule in COST_RULES for f in rule(ctx, cost)]

    prof = ctx.profile
    from_bits = severity_from_bits(
        cost.bits, prof.info_below_bits, prof.strong_from_bits
    )
    findings = [
        replace(f, verdict=max(f.verdict, from_bits)) if f.by_bits else f
        for f in findings
    ]
    verdict = max([from_bits, *(f.verdict for f in findings)])
    findings.sort(key=lambda f: (-f.verdict, f.rule))
    explanations: list[str] = []
    if explain:
        shown = [f for f in findings if f.verdict > Verdict.PERMIT]
        with_r8 = any(f.rule is RuleId.R8 for f in shown)
        explanations = [describe(f, wallet, lang, with_r8=with_r8) for f in shown]
        if (cost_text := describe_cost(cost, wallet, lang)) is not None:
            explanations.append(cost_text)
        if (leak_text := describe_leak(ctx.graph, ctx.coins, cost, lang)) is not None:
            explanations.append(leak_text)
    return Report(
        verdict=verdict,
        rules=frozenset(f.rule for f in findings if f.verdict > Verdict.PERMIT),
        bits=cost.bits,
        bits_per_observer={str(o): c.bits for o, c in cost.per_observer.items()},
        sats=cost.sats,
        explanations=tuple(explanations),
        findings=tuple(findings),
        cost=cost,
    )


def evaluate_coinjoin(
    wallet: Wallet,
    coins: Sequence[str],
    profile: Profile,
    *,
    engine: AnonsetEngine | None = None,
    lang: str = DEFAULT_LANG,
) -> Report:
    """Evaluate registering ``coins`` in the same coinjoin round."""
    ctx = _context(wallet, coins, profile, engine, None, None)
    findings = coinjoin_findings(ctx)
    verdict = max([Verdict.PERMIT, *(f.verdict for f in findings)])
    return Report(
        verdict=verdict,
        rules=frozenset(f.rule for f in findings),
        bits=0.0,
        explanations=tuple(describe_coinjoin(f, wallet, lang) for f in findings),
        findings=tuple(findings),
    )


def evaluate_cut(
    wallet: Wallet,
    coins: Sequence[str],
    profile: Profile,
    *,
    cut: str | None = None,
    engine: AnonsetEngine | None = None,
    lang: str = DEFAULT_LANG,
) -> Report:
    """Evaluate sending ``coins`` to cut ``cut`` (a new one when None or
    unknown), together with what that cut already sent."""
    engine = engine_for(wallet, profile, engine)
    ctx = _context(wallet, coins, profile, engine, None, None)
    existing = find(wallet, cut) if cut is not None else None
    already = tuple(
        c for c in (existing.sent if existing else ()) if c not in ctx.coins
    )
    own_sent = set(existing.sent) if existing else set()
    taken = {c: k for c, k in sent_in(wallet).items() if c not in own_sent}
    every = (*ctx.coins, *already)
    ctx = replace(ctx, coins=every, structure=engine.merge_structure(every))
    findings = cut_findings(ctx, already, taken)
    findings.sort(key=lambda f: (-f.verdict, f.rule))
    verdict = max([Verdict.PERMIT, *(f.verdict for f in findings)])
    return Report(
        verdict=verdict,
        rules=frozenset(f.rule for f in findings),
        bits=0.0,
        explanations=tuple(describe_cut(f, wallet, lang) for f in findings),
        findings=tuple(findings),
    )


def _context(
    wallet: Wallet,
    coins: Sequence[str],
    profile: Profile,
    engine: AnonsetEngine | None,
    height: int | None,
    destination: str | None,
) -> Context:
    engine = engine_for(wallet, profile, engine)
    unique = tuple(dict.fromkeys(coins))
    if not unique:
        raise ValueError("no coins to evaluate")
    missing = [c for c in unique if not wallet.is_unspent(c)]
    if missing:
        raise ValueError(f"not unspent own coins: {', '.join(missing)}")
    return Context(
        wallet=wallet,
        graph=engine.graph,
        engine=engine,
        profile=profile,
        coins=unique,
        structure=engine.merge_structure(unique),
        height=height,
        destination=destination,
    )
