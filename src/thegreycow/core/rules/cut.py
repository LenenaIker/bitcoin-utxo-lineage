"""What sending coins to a trail cut means.

The coins of one cut never meet on the chain, but the service sees them
together, and the return inherits all their founders. So the groups follow
R1 as in a merge, and sisters (or coins with a common ancestor) only warn:
the service sees them together, the public does not.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations

from thegreycow.core.cuts.cuts import min_amount
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.rules.base import Context
from thegreycow.core.rules.findings import (
    CutRelated,
    CutSmall,
    CutTaken,
    CutWait,
    Finding,
    Pair,
    Unlabelled,
)
from thegreycow.core.rules.spend import r0_unlabelled, r1_groups


def cut_findings(
    ctx: Context, already: Sequence[str], taken: dict[str, str]
) -> list[Finding]:
    """Findings for sending ``ctx.coins`` to a cut that already has
    ``already`` sent. ``taken`` maps coins already in some cut to it.
    ``ctx.coins`` holds the new coins followed by ``already``."""
    new = [c for c in ctx.coins if c not in already]
    findings: list[Finding] = []
    for coin in new:
        if coin in taken:
            findings.append(Finding(Verdict.BLOCK, CutTaken(coin, taken[coin])))
    waiting = set(ctx.wallet.waiting_confirmation())
    findings += [Finding(Verdict.BLOCK, CutWait(c)) for c in new if c in waiting]
    findings += [
        f
        for f in r0_unlabelled(ctx)
        if isinstance(f.data, Unlabelled) and f.data.coin in new
    ]
    findings += r1_groups(ctx)
    smallest = min_amount(ctx.wallet.settings)
    for coin in new:
        amount = ctx.graph.output(coin).amount
        if amount < smallest:
            findings.append(Finding(Verdict.WARNING, CutSmall(coin, amount, smallest)))
    related: list[Pair] = sorted(
        {
            _ordered(a, b)
            for a, b in combinations(ctx.coins, 2)
            if (a in new or b in new) and ctx.graph.common_ancestors(a, b)
        }
        | {
            _ordered(*pair)
            for coins in ctx.graph.sisters(ctx.coins).values()
            for pair in combinations(coins, 2)
            if pair[0] in new or pair[1] in new
        }
    )
    if related:
        findings.append(Finding(Verdict.WARNING, CutRelated(tuple(related))))
    return findings


def _ordered(a: str, b: str) -> Pair:
    return (a, b) if a <= b else (b, a)
