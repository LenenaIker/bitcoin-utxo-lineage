"""Branch and bound over subsets of up to ``max_inputs`` coins.

Coins are explored from the largest amount down, so the amount is reached
early. A partial set S is pruned when:

- even the largest remaining coins cannot pay the amount and the fee, or
- its lower bound reaches the worst of the best ``top`` found so far.

The lower bound of every superset of S is ``priv(S) + min_fee(S)``:
``min_fee`` grows with each input, and the privacy cost never decreases when
a coin is added, so ``priv(S) >= priv(P)`` for every pair P inside S. The
pair matrix gives that bound cheaply; the exact cost is computed only for
sets that pay the amount. A pair that blocks is never extended, nor is a
paying set that blocks: adding a coin never lowers the verdict (tested in
tests/properties). Below a paying set the bound uses its exact privacy
cost instead of its pairs'.

With a ``budget``, the search stops once it has spent that many exact
evaluations and raises ``Exhausted`` with the best found so far.

``greedy`` builds one set quickly, largest coins first: the seed of the
genetic search.
"""

from __future__ import annotations

import bisect
import itertools
from collections.abc import Sequence

from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select.evaluator import Evaluator, Proposal


class Exhausted(Exception):
    """The branch and bound spent its budget; ``best`` is what it found."""

    def __init__(self, best: list[Proposal]) -> None:
        super().__init__("branch and bound budget spent")
        self.best = best


def merge(a: Sequence[Proposal], b: Sequence[Proposal], top: int) -> list[Proposal]:
    """The best ``top`` of two searches, without repeats."""
    unique = {p.key(): p for p in (*a, *b)}
    return [unique[k] for k in sorted(unique)][:top]


def greedy(
    ev: Evaluator, candidates: Sequence[str], max_inputs: int, below: Verdict
) -> list[str] | None:
    """Largest coins first, keeping each one that leaves the set below
    ``below``, until the set pays the amount. Quick and seldom the cheapest:
    a seed, not an answer. ``None`` when it never pays."""
    coins = sorted(candidates, key=lambda c: (-ev.amounts[c], c))
    chosen: list[str] = []
    for coin in coins:
        if len(chosen) >= max_inputs:
            break
        trial = [*chosen, coin]
        if ev.report(trial).verdict < below:
            chosen = trial
            if ev.fee_plan(chosen) is not None:
                return chosen
    return None


def pair_matrix(
    ev: Evaluator, coins: Sequence[str]
) -> tuple[dict[frozenset[str], float], set[frozenset[str]]]:
    """Privacy sats of every single coin and pair, and the pairs that block."""
    priv: dict[frozenset[str], float] = {}
    blocked: set[frozenset[str]] = set()
    for c in coins:
        priv[frozenset((c,))] = ev.report([c]).sats
    for a, b in itertools.combinations(coins, 2):
        report = ev.report([a, b])
        key = frozenset((a, b))
        if report.verdict is Verdict.BLOCK:
            blocked.add(key)
        priv[key] = report.sats
    return priv, blocked


def branch_and_bound(
    ev: Evaluator,
    candidates: Sequence[str],
    max_inputs: int,
    top: int,
    *,
    budget: int | None = None,
) -> list[Proposal]:
    limit = None if budget is None else ev.evaluations + budget
    coins = sorted(candidates, key=lambda c: (-ev.amounts[c], c))
    if not coins:
        return []
    priv, blocked = pair_matrix(ev, coins)
    amounts = [ev.amounts[c] for c in coins]
    best: list[Proposal] = []
    keys: list[tuple[float, int, tuple[str, ...]]] = []

    def worst_total() -> float:
        return best[-1].total if len(best) >= top else float("inf")

    def offer(p: Proposal) -> None:
        k = p.key()
        if k in keys:
            return
        i = bisect.bisect(keys, k)
        keys.insert(i, k)
        best.insert(i, p)
        del keys[top:], best[top:]

    def reachable(start: int, room: int) -> int:
        return sum(amounts[start : start + room])

    def visit(start: int, chosen: list[str], total: int, bound: float) -> None:
        for i in range(start, len(coins)):
            if limit is not None and ev.evaluations > limit:
                raise Exhausted(best)
            coin = coins[i]
            if any(frozenset((coin, c)) in blocked for c in chosen):
                continue
            new = [*chosen, coin]
            pair_bound = max(
                [
                    priv[frozenset((coin,))],
                    *(priv[frozenset((coin, c))] for c in chosen),
                ]
            )
            priv_bound = max(bound, pair_bound)
            lower = priv_bound + ev.min_fee(new)
            if lower >= worst_total():
                continue
            new_total = total + amounts[i]
            room = max_inputs - len(new)
            need = ev.request.amount + ev.min_fee(new)
            if new_total + reachable(i + 1, room) < need:
                # The next coins are the largest left: if they do not reach,
                # no superset of ``new`` does.
                continue
            if new_total >= need:
                if (p := ev.proposal(new)) is not None:
                    offer(p)
                report = ev.report(new)
                if report.verdict is Verdict.BLOCK:
                    continue  # adding a coin never lowers the verdict
                # A paying set has its exact privacy cost: a tighter bound
                # for its supersets than its pairs.
                priv_bound = max(priv_bound, report.sats)
            if room > 0:
                visit(i + 1, new, new_total, priv_bound)

    visit(0, [], 0, 0.0)
    return best
