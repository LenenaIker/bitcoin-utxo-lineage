"""Which coins to cut, and what it costs.

The planner looks for the coins whose cut frees a payment: their returns,
together, must cover the amount plus the fee of paying it from one coin.
The cut consolidates: several coins sent apart can come back as one.

- One traceability group per cut (coins already joining groups count as
  their most identified one); if the profile still blocks the set (R1 within
  a group), the pool shrinks to coins with the same founders.
- Eligible coins: unspent, confirmed (or trusted), labelled, not already
  sent to a cut (a return may be cut again), not excluded and at least
  ``cut_min_amount``.
- First the coins of the most concentrated family (the coinjoin round
  behind the largest share of the unspent value), then the largest; at the
  end the coins that are no longer needed are dropped, smallest first.
- Each coin goes out alone, whole and without change: its mining fee is one
  input and one output at the given feerate; the service keeps its fee of
  what arrives (``cuts.service_fee``).

Between the plans of each group, the one that sends the least wins; on a
tie, the fewer coins. Within a group the choice is greedy (priority order,
then dropping what is not needed), not an exhaustive search: with one coin
per outgoing transaction and few eligible coins per group, the pruning
already reaches the least amount in the scenarios, and an exact search would
cost one ``evaluate_cut`` per subset.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from thegreycow.core.cuts.cuts import min_amount, offer, sent_in, service_fee
from thegreycow.core.model.domain import CutKind, CutOffer, Group, Output, Tx, Wallet
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.evaluate import evaluate_cut
from thegreycow.core.privacy.params import Profile, group_of
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select.fees import ScriptType, fee_for, script_type, tx_weight
from thegreycow.core.select.maxspend import MaxSpend, max_spend

SERVICE_OUTPUT = ScriptType.P2TR
"""Output type assumed for the service's deposit address (the largest of
the common ones, so the fee is not underestimated)."""


@dataclass(frozen=True)
class Family:
    """Unspent coins with a coinjoin round in their ancestry."""

    round: str
    coins: tuple[str, ...]
    value: int
    share: float
    """``value`` over the unspent value of the wallet."""


@dataclass(frozen=True)
class CutLeg:
    """One coin of a cut plan, sent whole to the service; ``back`` is what returns of
    it."""

    coin: str
    amount: int
    mining: int
    """Fee of the outgoing transaction."""
    service: int
    """What the service keeps."""

    @property
    def back(self) -> int:
        return self.amount - self.mining - self.service


@dataclass(frozen=True)
class CutPlan:
    """Coins of one ``group`` to send to one kind of service so that the returns cover
    ``target`` without merging groups or sisters."""

    kind: CutKind
    group: Group
    legs: tuple[CutLeg, ...]
    target: int
    """Sats the returns must cover: the payment plus its fee."""
    verdict: Verdict
    """Of ``evaluate_cut`` on the coins of the plan."""

    @property
    def coins(self) -> tuple[str, ...]:
        return tuple(leg.coin for leg in self.legs)

    @property
    def sent(self) -> int:
        return sum(leg.amount for leg in self.legs)

    @property
    def cost(self) -> int:
        return sum(leg.mining + leg.service for leg in self.legs)

    @property
    def back(self) -> int:
        return sum(leg.back for leg in self.legs)


def families(wallet: Wallet, graph: AncestryGraph | None = None) -> list[Family]:
    """The families of the unspent coins, most concentrated first."""
    g = graph or AncestryGraph(wallet)
    unspent = [c for c in wallet.unspent() if not g.is_virtual(c)]
    total = sum(g.output(c).amount for c in unspent)
    by_round: dict[str, list[str]] = {}
    for coin in unspent:
        for rnd in g.rounds(coin):
            by_round.setdefault(rnd, []).append(coin)
    result = []
    for rnd, coins in by_round.items():
        value = sum(g.output(c).amount for c in coins)
        share = value / total if total else 0.0
        result.append(Family(rnd, tuple(sorted(coins)), value, share))
    result.sort(key=lambda f: (-f.share, f.round))
    return result


def payment_fee(feerate: float) -> int:
    """Fee of paying from one coin, with a change (P2WPKH)."""
    weight = tx_weight([ScriptType.P2WPKH], [ScriptType.P2WPKH, ScriptType.P2WPKH])
    return fee_for(weight, feerate)


def leg(
    wallet: Wallet,
    coin: str,
    kind: CutKind,
    feerate: float,
    outputs: Mapping[str, tuple[Tx, Output]] | None = None,
) -> CutLeg:
    """What sending ``coin`` costs and brings back. ``outputs``: those of
    ``wallet.outputs()``, when the caller already has them."""
    out = (wallet.outputs() if outputs is None else outputs)[coin][1]
    in_type = script_type(out.address)
    mining = fee_for(tx_weight([in_type], [SERVICE_OUTPUT]), feerate)
    service = service_fee(wallet.settings, kind, max(out.amount - mining, 0))
    return CutLeg(coin, out.amount, mining, service)


def eligible(
    wallet: Wallet,
    graph: AncestryGraph,
    exclude: Iterable[str] = (),
) -> list[str]:
    """Coins the planner may send to a cut."""
    skip = set(exclude) | set(sent_in(wallet)) | set(wallet.waiting_confirmation())
    smallest = min_amount(wallet.settings)
    return [
        c
        for c in wallet.unspent()
        if c not in skip
        and not graph.is_virtual(c)
        and not graph.unlabelled_roots(c)
        and graph.founders(c)
        and graph.output(c).amount >= smallest
    ]


def _group(wallet: Wallet, graph: AncestryGraph, coin: str) -> Group:
    overrides = wallet.settings.group_overrides
    return max(group_of(wallet.founder(f).cls, overrides) for f in graph.founders(coin))


def plan_cut(
    wallet: Wallet,
    profile: Profile,
    amount: int,
    feerate: float,
    kind: CutKind = CutKind.FEDIMINT,
    *,
    exclude: Iterable[str] = (),
) -> CutPlan | None:
    """A cut whose returns pay ``amount`` sending as little as the greedy
    choice finds (see the module), or None."""
    plans = plan_cuts(wallet, profile, amount, feerate, kind, exclude=exclude)
    return plans[0] if plans else None


def plan_cuts(
    wallet: Wallet,
    profile: Profile,
    amount: int,
    feerate: float,
    kind: CutKind = CutKind.FEDIMINT,
    *,
    exclude: Iterable[str] = (),
) -> list[CutPlan]:
    """The plan of each traceability group that can pay ``amount``, best
    first (the one that sends the least; on a tie, the fewer coins)."""
    g = AncestryGraph(wallet)
    target = amount + payment_fee(feerate)
    coins = eligible(wallet, g, exclude)
    priority = _priority(wallet, g)
    outputs = wallet.outputs()
    legs = {c: leg(wallet, c, kind, feerate, outputs) for c in coins}
    pools: dict[Group, list[str]] = {}
    for coin in coins:
        pools.setdefault(_group(wallet, g, coin), []).append(coin)
    plans: list[CutPlan] = []
    for group, pool in sorted(pools.items()):
        found = _plan(wallet, profile, kind, pool, legs, priority, target, group)
        if found is None or found.verdict is Verdict.BLOCK:
            found = None
            by_founders: dict[frozenset[str], list[str]] = {}
            for coin in pool:
                by_founders.setdefault(g.founders(coin), []).append(coin)
            for sub in by_founders.values():
                cand = _plan(wallet, profile, kind, sub, legs, priority, target, group)
                if cand is None or cand.verdict is Verdict.BLOCK:
                    continue
                if found is None or _rank(cand) < _rank(found):
                    found = cand
        if found is not None:
            plans.append(found)
    return sorted(plans, key=_rank)


def offered_max(result: MaxSpend, wallet: Wallet, profile: Profile) -> int:
    """What can be paid before the point where a cut is offered: without a
    block or, if ``cut_offer`` says so, without a strong warning."""
    serious = offer(wallet.settings, profile.base) is CutOffer.SERIOUS
    chosen = result.no_serious if serious else result.no_block
    return 0 if chosen is None else int(chosen.amount)


def max_without_cut(
    wallet: Wallet,
    profile: Profile,
    feerate: float,
    *,
    exclude: Collection[str] = (),
) -> int:
    """``offered_max`` of the whole wallet, to any destination."""
    result = max_spend(wallet, profile, feerate, None, exclude=exclude)
    return offered_max(result, wallet, profile)


def max_with_cut(
    wallet: Wallet,
    feerate: float,
    kind: CutKind = CutKind.FEDIMINT,
    *,
    exclude: Iterable[str] = (),
) -> int:
    """The most one return could pay after cutting every eligible coin of
    one group (before the profile's checks)."""
    g = AncestryGraph(wallet)
    outputs = wallet.outputs()
    totals: dict[Group, int] = {}
    for coin in eligible(wallet, g, exclude):
        grp = _group(wallet, g, coin)
        back = leg(wallet, coin, kind, feerate, outputs).back
        totals[grp] = totals.get(grp, 0) + back
    best = max(totals.values(), default=0)
    return max(best - payment_fee(feerate), 0)


def _priority(wallet: Wallet, g: AncestryGraph) -> dict[str, float]:
    share: dict[str, float] = {}
    for fam in families(wallet, g):
        for coin in fam.coins:
            share[coin] = max(share.get(coin, 0.0), fam.share)
    return share


def _plan(
    wallet: Wallet,
    profile: Profile,
    kind: CutKind,
    pool: Sequence[str],
    legs: dict[str, CutLeg],
    priority: dict[str, float],
    target: int,
    group: Group,
) -> CutPlan | None:
    order = sorted(pool, key=lambda c: (-priority.get(c, 0.0), -legs[c].amount, c))
    chosen: list[str] = []
    total = 0
    for coin in order:
        if total >= target:
            break
        if legs[coin].back <= 0:
            continue
        chosen.append(coin)
        total += legs[coin].back
    if total < target:
        return None
    for coin in sorted(chosen, key=lambda c: (legs[c].amount, c)):
        if total - legs[coin].back >= target:
            chosen.remove(coin)
            total -= legs[coin].back
    report = evaluate_cut(wallet, chosen, profile)
    return CutPlan(kind, group, tuple(legs[c] for c in chosen), target, report.verdict)


def _rank(plan: CutPlan) -> tuple[int, int, tuple[str, ...]]:
    return (plan.sent, len(plan.legs), plan.coins)
