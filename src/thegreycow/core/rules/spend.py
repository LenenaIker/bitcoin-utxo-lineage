"""Rules R0 to R9 for spending a set of coins (design v2, "Reglas").

Each rule is a function ``Context -> list[Finding]``. Blocking rules are
constraints; the others are warnings whose severity may follow the bits.

The evaluation runs in two phases: ``SPEND_RULES`` first, whose fixed bits
(R9) enter the privacy cost, and then ``COST_RULES``, which need that cost
(R5).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from itertools import combinations

from thegreycow.core.model.domain import Group, is_revelation_founder
from thegreycow.core.privacy.anonset import Observer
from thegreycow.core.privacy.cost import PrivacyCost
from thegreycow.core.privacy.params import (
    CooldownSeverity,
    MixTreatment,
    mix_treatment,
    sisters_block,
)
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.rules.base import Context
from thegreycow.core.rules.findings import (
    Cooldown,
    CrossGroups,
    CrossGroupsByTable,
    CrossGroupsPermissive,
    Finding,
    FirstLink,
    FreeLink,
    Immature,
    Intersection,
    Pair,
    PostMixChange,
    ReusedAddress,
    SameGroup,
    Sisters,
    UndoesMix,
    Unlabelled,
)

Rule = Callable[[Context], list[Finding]]
CostRule = Callable[[Context, PrivacyCost], list[Finding]]


def r0_unlabelled(ctx: Context) -> list[Finding]:
    """External deposit without a label: block until it is labelled."""
    return [
        Finding(Verdict.BLOCK, Unlabelled(coin, tuple(sorted(roots))))
        for coin in ctx.coins
        if (roots := ctx.graph.unlabelled_roots(coin))
    ]


def r1_groups(ctx: Context) -> list[Finding]:
    """Coins of groups, or of a kind of pair, that the profile keeps apart.

    The identified group with another one is always blocked, except in
    permissive mode when, after the merge, every founder ends with p <= the
    profile's ``r1_max_p`` (1/100 by default) for every observer: then it
    is a strong warning. A financial trail founder with an untraced one
    follows the mixing table: blocked as above, a strong warning at least
    (cost), or nothing (free). Two founders of the same group whose table
    entry is a block are blocked when the history did not link them yet.
    """
    groups = ctx.groups()
    findings = _r1_same_group(ctx, groups)
    if len(groups) < 2:
        return findings
    by_group = {int(g): tuple(sorted(fs)) for g, fs in groups.items()}
    if Group.IDENTIFIED not in groups:
        treatment = mix_treatment(ctx.profile, *groups)
        if treatment is MixTreatment.FREE:
            return findings
        if treatment is MixTreatment.COST:
            return [
                *findings,
                Finding(Verdict.STRONG_WARNING, CrossGroupsByTable(by_group)),
            ]
    return findings + _r1_cross(ctx, by_group)


def _r1_cross(ctx: Context, by_group: dict[int, tuple[str, ...]]) -> list[Finding]:
    if ctx.profile.r1_permissive:
        engine = ctx.engine
        worst = min(engine.merged_anonset(ctx.coins, o) for o in engine.observers)
        if 1 / worst <= ctx.profile.r1_max_p:
            return [
                Finding(Verdict.STRONG_WARNING, CrossGroupsPermissive(by_group, worst))
            ]
    return [Finding(Verdict.BLOCK, CrossGroups(by_group))]


def _r1_same_group(ctx: Context, groups: dict[Group, frozenset[str]]) -> list[Finding]:
    """Founders of one group whose table entry is a block, joined for the
    first time: not already together in one coin nor linked by history."""
    findings = []
    for group in sorted(groups):
        if mix_treatment(ctx.profile, group, group) is not MixTreatment.BLOCK:
            continue
        together = [ctx.graph.founders(c) for c in ctx.coins]
        pairs = [
            (f, h)
            for f, h in combinations(sorted(groups[group]), 2)
            if not any(f in fs and h in fs for fs in together)
            and ctx.engine.already_linked(f, h, Observer.CHAIN) == 0
        ]
        if pairs:
            findings.append(Finding(Verdict.BLOCK, SameGroup(int(group), tuple(pairs))))
    return findings


def r2_undoes_mix(ctx: Context) -> list[Finding]:
    """A mixed coin with its toxic change, a pre-mix ancestor or a coin of the
    same transparent cluster as the round's input."""
    return [Finding(Verdict.BLOCK, d) for d in _r2_links(ctx)]


def r3_maturity(ctx: Context) -> list[Finding]:
    """Post-mix coin below A_min or the minimum blind hops (chain observer)."""
    p = ctx.profile
    if not p.r3_enabled:
        return []
    findings = []
    for coin in ctx.coins:
        if not ctx.is_post_mix(coin):
            continue
        a = ctx.engine.anonset(coin)
        hops = ctx.graph.blind_hops(coin)
        if a < p.a_min or hops < p.min_blind_hops:
            maturity = ctx.engine.maturity(coin)
            findings.append(
                Finding(
                    Verdict.BLOCK,
                    Immature(
                        coin=coin,
                        anonset=a,
                        a_min=p.a_min,
                        hops=hops,
                        min_hops=p.min_blind_hops,
                        rounds_left=maturity.rounds_left,
                    ),
                )
            )
    return findings


def _sister_verdict(ctx: Context) -> Verdict:
    """R4 and R8 block when the profile says so; otherwise a strong warning."""
    return Verdict.BLOCK if sisters_block(ctx.profile) else Verdict.STRONG_WARNING


def r4_sisters(ctx: Context) -> list[Finding]:
    """Outputs of the same round spent together."""
    findings = []
    for rnd in sorted(ctx.structure.sister_rounds()):
        coins = tuple(sorted(link_coins(ctx, rnd)))
        via = tuple(
            (c, behind)
            for c in coins
            if (behind := ctx.graph.blind_behind(c)) not in (None, c)
        )
        findings.append(
            Finding(_sister_verdict(ctx), Sisters(rnd, coins, via), by_bits=True)
        )
    return findings


def r6_reused_address(ctx: Context) -> list[Finding]:
    """Payment to an address that already appears in the wallet history."""
    if ctx.destination is not None and ctx.destination in ctx.graph.used_addresses():
        return [Finding(Verdict.STRONG_WARNING, ReusedAddress(ctx.destination))]
    return []


def r7_post_mix_change(ctx: Context) -> list[Finding]:
    """Change of a post-mix payment: the payee knows it is ours. So is the
    return of a weak cut of that change: the cut did not hide it."""
    findings = []
    for coin in ctx.coins:
        change = ctx.graph.payment_change_behind(coin)
        if change is None or not ctx.is_post_mix(coin):
            continue
        data = PostMixChange(
            coin, len(ctx.coins) > 1, change=None if change == coin else change
        )
        findings.append(Finding(Verdict.INFO, data, by_bits=True))
    return findings


def r8_intersection(ctx: Context) -> list[Finding]:
    """Outputs of different rounds with a common ancestor: one finding per pair."""
    r2_rounds = {(d.mixed, d.round) for d in _r2_links(ctx)}
    findings = []
    for link in ctx.structure.pairs:
        rounds = sorted(
            {r for r in link.nullified_u if (link.u, r) not in r2_rounds}
            | {r for r in link.nullified_v if (link.v, r) not in r2_rounds}
        )
        if rounds:
            common = ctx.graph.lowest_common_ancestors(link.u, link.v)
            founders = sorted({f for c in common for f in ctx.graph.founders(c)})
            findings.append(
                Finding(
                    _sister_verdict(ctx),
                    Intersection(
                        pair=(link.u, link.v),
                        rounds=tuple(rounds),
                        common=tuple(sorted(common)),
                        founders=tuple(founders),
                    ),
                    by_bits=True,
                )
            )
    return findings


def r9_cooldown(ctx: Context) -> list[Finding]:
    """Post-mix coin spent before the cooldown. Never blocks."""
    p = ctx.profile
    if ctx.height is None:
        return []
    findings = []
    for coin in ctx.coins:
        heights = [
            h
            for rnd in ctx.graph.rounds(coin)
            if (h := ctx.wallet.tx(rnd).height) is not None
        ]
        if not heights:
            continue
        elapsed = ctx.height - max(heights)
        if elapsed < p.cooldown_blocks:
            findings.append(
                Finding(
                    _cooldown_verdict(ctx),
                    Cooldown(coin, elapsed, p.cooldown_blocks),
                    bits=p.cooldown_bits,
                )
            )
    # The fixed bits are paid once per spend, not once per coin.
    if len(findings) > 1:
        findings = [findings[0]] + [replace(f, bits=0.0) for f in findings[1:]]
    return findings


def r5_first_link(ctx: Context, cost: PrivacyCost) -> list[Finding]:
    """Founders of the same group linked for the first time (or more strongly
    than before). Needs the cost, so it runs after the others.

    A pair the mixing table marks free costs nothing, but it still gets a
    line of information: if one of those counterparts talks, both coins are
    linked."""
    pairs: list[Pair] = []
    free: list[Pair] = []
    cross = False
    untraced: set[str] = set()
    for link in cost.worst.links:
        gf = ctx.engine.founder_group(link.f)
        gg = ctx.engine.founder_group(link.g)
        # The table never frees a revelation.
        revealed = is_revelation_founder(link.f) or is_revelation_founder(link.g)
        if not revealed and mix_treatment(ctx.profile, gf, gg) is MixTreatment.FREE:
            if link.p_after > link.already_linked:
                free.append((link.f, link.g))
                if gf != gg:
                    cross = True
                    untraced.add(link.f if gf is Group.UNTRACED else link.g)
        elif link.bits > 0 and gf == gg:
            pairs.append((link.f, link.g))
    findings = []
    if pairs:
        findings.append(Finding(Verdict.INFO, FirstLink(tuple(pairs)), by_bits=True))
    if free:
        tied = None
        if cross:
            # The coins of this spend that carry those untraced origins.
            tied = tuple(
                (c, ctx.graph.output(c).amount)
                for c in ctx.coins
                if ctx.graph.founders(c) & untraced
            )
        findings.append(Finding(Verdict.INFO, FreeLink(tuple(free), cross, tied)))
    return findings


SPEND_RULES: tuple[Rule, ...] = (
    r0_unlabelled,
    r1_groups,
    r2_undoes_mix,
    r3_maturity,
    r4_sisters,
    r6_reused_address,
    r7_post_mix_change,
    r8_intersection,
    r9_cooldown,
)


COST_RULES: tuple[CostRule, ...] = (r5_first_link,)
"""Rules that need the privacy cost of the spend; they run after the cost."""


def link_coins(ctx: Context, rnd: str) -> set[str]:
    return {
        c
        for link in ctx.structure.pairs
        if rnd in link.sister_rounds
        for c in (link.u, link.v)
    }


def _cooldown_verdict(ctx: Context) -> Verdict:
    if ctx.profile.cooldown_severity is CooldownSeverity.WARNING:
        return Verdict.WARNING
    return Verdict.INFO


def _r2_links(ctx: Context) -> tuple[UndoesMix, ...]:
    """Nullified rounds whose input is in the same cluster as the other coin
    (R2, and what R8 leaves to it). Computed once per context."""
    return ctx.undone_mixes
