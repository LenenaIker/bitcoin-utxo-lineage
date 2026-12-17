"""Effective anonset per observer (design v2).

Composition rules:

- **Receive**: A = 1. The return of a weak trail cut is the exception: it
  gets the merged anonset of the coins sent, as a normal transaction would
  (``graph``).
- **Blind edge** (equal output of a coinjoin).

      gain      = min((k - j)(1 - s) / j, foreign_inputs)
      start     = min A(x) over own inputs x
      start_s   = min (A(x) - P(x)) over own inputs x
      A(output) = max(start_s + gain, gain + 1, start)

- **Coinjoin change** (toxic): min A of the round's own inputs.
- **Normal transaction**: the outputs get the merged anonset of the inputs
  (``merged_anonset``: the floor ``min A / 2^(n - 1)`` and rules a, b, c).
- **Payjoin**: sent, as a normal transaction (its change is payment change).
  Received, A = 1 for every observer: the virtual root of the incoming sats
  starts at 1 like a deposit, and the payer knows which input was ours.
- **Recipient observer**: the change of a payment has A = 1, because the payee
  knows it is ours. Everything downstream composes as for the chain.

``wasabi_anonset`` is the reference the invariant compares against: the same
composition as Wasabi's BlockchainAnalyzer (s = 0, weighted average start for
equal outputs, average penalty aggregation, every output of a payment at 1,
and the minimum of the own inputs for an output of a payjoin, which Wasabi
analyses as a coinjoin without equal outputs).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from thegreycow.core.model import merge
from thegreycow.core.model.domain import Group, Tx, TxType, Wallet
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.model.merge import MergeStructure, OverrideKind
from thegreycow.core.privacy.params import (
    MAX_PENALTY_LEVELS,
    Profile,
    group_of,
    pair_sensitivity,
)

_Frozen = tuple[tuple[str, OverrideKind], ...]
"""Round overrides as a hashable, sorted tuple."""

DEFAULT_K_PAIR = 1
"""``k_pair`` when the round does not say: the most conservative value (the
merged sisters gain nothing from that round)."""

MATURITY_WINDOW = 10
"""Rounds of the same coordinator and denomination used to estimate k."""


class Observer(StrEnum):
    """Who looks at the coins: anyone reading the chain, the recipient of a payment,
    who knows its change is ours, or whoever holds the leaked data of the
    wallet's revelations, who knows the revealed coins are ours."""

    CHAIN = "chain"
    RECIPIENT = "recipient"
    LEAK = "leak"
    """The chain plus every revelation (leaks end up in the same hands). A
    revealed coin is A = 1; the rest composes as for the chain. Only an
    observer of the wallet when it has revelations
    (``AnonsetEngine.observers``)."""


OBSERVERS: tuple[Observer, ...] = (Observer.CHAIN, Observer.RECIPIENT)
"""The observers of every wallet; ``AnonsetEngine.observers`` adds the leak
when there are revelations."""


def intersect(anonsets: Iterable[float]) -> float:
    """Floor of a merge: ``min A / 2^(n - 1)``, never below 1."""
    values = list(anonsets)
    if not values:
        return 1.0
    return max(1.0, min(values) / 2.0 ** (len(values) - 1))


Aggregate = Callable[[Sequence[tuple[float, int]]], float]
"""How the values of several inputs, with their amounts, become one."""


def _minimum(values: Sequence[tuple[float, int]]) -> float:
    return min(v for v, _ in values)


def _weighted_average(values: Sequence[tuple[float, int]]) -> float:
    total = sum(w for _, w in values)
    return sum(v * w for v, w in values) / total


def _maximum(values: Sequence[tuple[float, int]]) -> float:
    return max(v for v, _ in values)


@dataclass(frozen=True)
class _Composition:
    """How one observer composes anonsets along the graph. The defaults are
    TheGreyCow's model; Wasabi's reference changes four of them."""

    key: str
    sybil: float
    payment_change_is_one: bool
    """Payment change (and, for Wasabi, every output of a payment) is A = 1."""
    merge_rules: bool = True
    """Rules a, b and c of a merge on top of its floor (``merge``)."""
    payjoin_as_coinjoin: bool = False
    """An output of a payjoin gets the minimum of the own inputs, as Wasabi
    analyses a payjoin: a coinjoin without equal outputs."""
    start: Aggregate = _minimum
    """Start of a blind output from its round's own inputs."""
    penalty: Aggregate = _maximum
    """Remix penalty from the branches of the lineage."""
    revealed: frozenset[str] = frozenset()
    """Coins this observer ties to their owner: A = 1."""


@dataclass(frozen=True)
class Maturity:
    rounds_left: int | None
    """None when the coin has never been mixed (no denomination to estimate)."""
    remix_cost: int | None
    """Estimated mining cost of the remaining rounds, if the fee is known."""
    remix_cost_warning: bool


class AnonsetEngine:
    """Effective anonsets of a wallet's coins under a profile, per observer and as
    Wasabi computes them, with maturity and merge helpers on top (see the module). It
    memoizes, so one engine serves every question about the same wallet and profile."""

    @classmethod
    def for_wallet(cls, wallet: Wallet, profile: Profile) -> AnonsetEngine:
        """The engine of ``wallet`` under ``profile``, with a new graph."""
        return cls(AncestryGraph(wallet), profile)

    def __init__(self, graph: AncestryGraph, profile: Profile) -> None:
        self.graph = graph
        self.profile = profile
        s = profile.sybil_discount
        self._compositions = {
            Observer.CHAIN: _Composition("chain", s, payment_change_is_one=False),
            Observer.RECIPIENT: _Composition(
                "recipient", s, payment_change_is_one=True
            ),
            Observer.LEAK: _Composition(
                "leak",
                s,
                payment_change_is_one=False,
                revealed=graph.revealed_coins(),
            ),
        }
        self.observers: tuple[Observer, ...] = OBSERVERS + (
            (Observer.LEAK,) if graph.revealed_coins() else ()
        )
        """The observers of this wallet: the leak only with revelations."""
        self._wasabi = _Composition(
            "wasabi",
            0.0,
            payment_change_is_one=True,
            merge_rules=False,
            payjoin_as_coinjoin=True,
            start=_weighted_average,
            penalty=_weighted_average,
        )
        self._memo: dict[tuple[str, str, _Frozen], float] = {}
        self._reaches: dict[str, frozenset[str]] = {}
        self._structures: dict[tuple[tuple[str, ...], int | None], MergeStructure] = {}
        self._pair_links: dict[tuple[str, str, int | None], merge.PairLink] = {}
        """``merge`` pair analyses: they depend only on the immutable graph,
        and the Selector asks for the same pairs many times."""
        self._linked: dict[tuple[str, str, Observer], float] = {}
        self._sensitivity: dict[tuple[str, str], float] = {}
        self._clusters_of: dict[Observer, dict[str, dict[str, float]]] = {}
        self._penalties: dict[tuple[str, str, int, str], float] = {}
        self._groups: dict[str, Group] = {}

    # Public API

    def anonset(self, coin: str, observer: Observer = Observer.CHAIN) -> float:
        return self._anonset(coin, self._compositions[observer])

    def anonsets(self, coin: str) -> dict[Observer, float]:
        return {o: self.anonset(coin, o) for o in self.observers}

    def wasabi_anonset(self, coin: str) -> float:
        return self._anonset(coin, self._wasabi)

    def round_gain(self, tx: Tx, amount: int, sybil: float | None = None) -> float:
        """Gain of one own equal output of ``amount`` in coinjoin ``tx``."""
        assert tx.round is not None
        s = self.profile.sybil_discount if sybil is None else sybil
        k = tx.round.k[amount]
        j = _own_count(tx, amount)
        return min((k - j) * (1 - s) / j, float(tx.round.foreign_inputs))

    def maturity(self, coin: str, amount: int | None = None) -> Maturity:
        """Rounds still needed to reach A_min and the minimum blind hops.

        The gain per future round assumes one own output and the average k
        and foreign inputs of the last rounds of the same coordinator and
        denomination in the wallet.
        """
        g = self.graph
        out = g.output(coin)
        hops = g.blind_hops(coin)
        # The worst observer: the recipient of a payment sees its change with
        # A = 1, so the change needs rounds.
        a = min(self.anonsets(coin).values())
        p = self.profile
        if a >= p.a_min and hops >= p.min_blind_hops:
            return Maturity(rounds_left=0, remix_cost=0, remix_cost_warning=False)

        # A weak cut's return is as if the coin sent had come here directly:
        # its next rounds are those of that coin's denomination.
        behind = g.blind_behind(coin) or coin
        denomination = amount if amount is not None else _denomination(g, behind)
        coordinator = g.created_by(behind).round
        stats = self._round_stats(
            denomination, coordinator.coordinator if coordinator else None
        )
        if denomination is None or stats is None:
            return Maturity(rounds_left=None, remix_cost=None, remix_cost_warning=False)

        k_avg, foreign_avg = stats
        gain = min((k_avg - 1) * (1 - p.sybil_discount), foreign_avg)
        if gain <= 0:
            # Rounds that add nothing (k = 1 in every one): no estimate, as
            # without rounds, instead of dividing by zero.
            return Maturity(rounds_left=None, remix_cost=None, remix_cost_warning=False)
        by_anonset = 0 if a >= p.a_min else math.ceil((p.a_min - a) / gain - 1e-9)
        rounds_left = max(by_anonset, p.min_blind_hops - hops, 0)

        fee = g.wallet.settings.remix_fee_per_round
        cost = None if fee is None else rounds_left * fee
        warning = (
            cost is not None and cost > out.amount * p.remix_cost_warning_pct / 100
        )
        return Maturity(
            rounds_left=rounds_left, remix_cost=cost, remix_cost_warning=warning
        )

    def merged_anonset(
        self,
        coins: Sequence[str],
        observer: Observer = Observer.CHAIN,
        *,
        before: int | None = None,
    ) -> float:
        """Anonset of the set S after spending it together: the floor
        ``min A / 2^(n - 1)`` and the merge rules a, b and c.

        ``before``: evaluate with the clusters known before that transaction
        index (for past merges); by default, the whole history.
        """
        return self._merged(tuple(coins), self._compositions[observer], (), before)

    def anonset_with(
        self,
        coin: str,
        overrides: Mapping[str, OverrideKind],
        observer: Observer = Observer.CHAIN,
    ) -> float:
        """Anonset of ``coin`` with some rounds of its lineage overridden."""
        return self._anonset(coin, self._compositions[observer], _freeze(overrides))

    def merge_structure(
        self, coins: Sequence[str], before: int | None = None
    ) -> MergeStructure:
        key = (tuple(dict.fromkeys(coins)), before)
        if key not in self._structures:
            self._structures[key] = merge.analyze(
                self.graph, key[0], before, memo=self._pair_links
            )
        return self._structures[key]

    def already_linked(
        self, f: str, h: str, observer: Observer = Observer.CHAIN
    ) -> float:
        """How strongly the wallet's history already links founders ``f`` and
        ``h``, as a probability: the largest ``min(1 / A(c), 1 / A(d))`` over
        coins c with f and d with h in the same transparent cluster (c = d
        included), 0 if none. Founders a strong trail cut passed on do not
        count (``graph.linked_founders``)."""
        key = (f, h, observer)
        if key not in self._linked:
            self._linked[key] = self._compute_linked(f, h, observer)
        return self._linked[key]

    def founder_group(self, founder: str) -> Group:
        """Traceability group of a founder, with the wallet's overrides."""
        if founder not in self._groups:
            wallet = self.graph.wallet
            cls = wallet.founder(founder).cls
            self._groups[founder] = group_of(cls, wallet.settings.group_overrides)
        return self._groups[founder]

    def pair_sensitivity(self, f: str, h: str) -> float:
        """``params.pair_sensitivity`` of two founders of the wallet under
        this engine's profile."""
        key = (f, h)
        if key not in self._sensitivity:
            wallet = self.graph.wallet
            self._sensitivity[key] = pair_sensitivity(
                wallet.founder(f), wallet.founder(h), wallet.settings, self.profile
            )
        return self._sensitivity[key]

    def _compute_linked(self, f: str, h: str, observer: Observer) -> float:
        """The best ``min(p(c), p(d))`` over coins c with f and d with h of
        one cluster is, per cluster, the min of the two founders' best p:
        the index below gives it without visiting every pair of coins."""
        index = self._founder_clusters(observer)
        by_f, by_h = index.get(f, {}), index.get(h, {})
        best = 0.0
        for root in by_f.keys() & by_h.keys():
            best = max(best, min(by_f[root], by_h[root]))
        return best

    def _founder_clusters(self, observer: Observer) -> dict[str, dict[str, float]]:
        """Founder -> transparent cluster -> the largest ``1 / A`` among the
        coins of that cluster the chain ties to the founder."""
        if observer not in self._clusters_of:
            g = self.graph
            index: dict[str, dict[str, float]] = {}
            revealed = g.revealed_coins() if observer is Observer.LEAK else frozenset()
            for c in g.coins():
                founders = g.linked_founders(c)
                if not founders:
                    continue
                p = 1 / self.anonset(c, observer)
                # The leak knows every revealed coin is ours: one cluster.
                root = "rev:" if c in revealed else g.cluster_root(c)
                for f in founders:
                    by_root = index.setdefault(f, {})
                    by_root[root] = max(by_root.get(root, 0.0), p)
            self._clusters_of[observer] = index
        return self._clusters_of[observer]

    # Composition

    def _anonset(self, coin: str, comp: _Composition, overrides: _Frozen = ()) -> float:
        # Only the overrides of rounds the computation of ``coin`` reaches
        # change it: dropping the others gives the same value and keeps the
        # memo from growing with every combination of merges above (a
        # wallet with many remixes and merges took minutes per coin).
        if overrides:
            reach = self._reach(coin)
            overrides = tuple(o for o in overrides if o[0] in reach)
        key = (coin, comp.key, overrides)
        if key not in self._memo:
            self._memo[key] = self._compute(coin, comp, overrides)
        return self._memo[key]

    def _reach(self, coin: str) -> frozenset[str]:
        """Coinjoins whose override ``_compute`` may look up for ``coin``:
        those that created a blind coin it recurses into, through inputs and
        the coins a weak cut sent."""
        if coin not in self._reaches:
            g = self.graph
            tx = g.created_by(coin)
            if tx.type is TxType.RECEIVE:
                parents: tuple[str, ...] = g.cut_parents(coin)
            else:
                parents = tuple(tx.inputs)
            found: set[str] = set()
            for x in parents:
                found |= self._reach(x)
            if tx.type is TxType.COINJOIN and g.is_blind_output(coin):
                found.add(tx.id)
            self._reaches[coin] = frozenset(found)
        return self._reaches[coin]

    def _merged(
        self,
        coins: tuple[str, ...],
        comp: _Composition,
        outer: _Frozen,
        before: int | None,
    ) -> float:
        floor = intersect(self._anonset(c, comp, outer) for c in coins)
        if not comp.merge_rules or len(coins) < 2:
            return floor
        structure = self.merge_structure(coins, before)
        rule = min(
            self._anonset(c, comp, _combine(outer, structure.overrides.get(c, {})))
            for c in coins
        )
        return min(floor, rule)

    def _compute(self, coin: str, comp: _Composition, overrides: _Frozen) -> float:
        g = self.graph
        if coin in comp.revealed:
            return 1.0
        tx = g.created_by(coin)
        if tx.type is TxType.RECEIVE:
            sent = g.cut_parents(coin)
            if sent:  # a weak cut: as if what was sent came here directly
                return self._merged(sent, comp, overrides, g.tx_index(tx.id))
            return 1.0
        inputs = tx.inputs
        if tx.type is TxType.PAYJOIN:
            if comp.payjoin_as_coinjoin:
                return min(self._anonset(x, comp, overrides) for x in inputs)
            if tx.incoming is not None:
                return 1.0
        if tx.type in (TxType.NORMAL, TxType.PAYJOIN):
            if comp.payment_change_is_one and g.is_payment_change(coin):
                return 1.0
            return self._merged(inputs, comp, overrides, g.tx_index(tx.id))
        # Coinjoin.
        if not g.is_blind_output(coin):
            return min(self._anonset(x, comp, overrides) for x in inputs)
        assert tx.round is not None
        amount = g.output(coin).amount
        override = dict(overrides).get(tx.id)
        if override is OverrideKind.NULLIFY:
            gain = 0.0
        elif override is OverrideKind.PAIR:
            k_pair = tx.round.k_pair.get(amount, DEFAULT_K_PAIR)
            gain = min((k_pair - 1) * (1 - comp.sybil), float(tx.round.foreign_inputs))
        else:
            gain = self.round_gain(tx, amount, comp.sybil)
        aggregate = comp.start
        start = aggregate(
            [(self._anonset(x, comp, overrides), g.output(x).amount) for x in inputs]
        )
        start_s = aggregate(
            [
                (
                    self._anonset(x, comp, overrides) - self._penalty(x, tx, 1, comp),
                    g.output(x).amount,
                )
                for x in inputs
            ]
        )
        return max(start_s + gain, gain + 1, start)

    def _penalty(self, coin: str, current: Tx, depth: int, comp: _Composition) -> float:
        """Peers of an earlier round of our lineage that come back in
        ``current`` (Wasabi's ComputeInputSanction, as a positive number).

        No (1 - s) discount: when the earlier gain was capped by its foreign
        inputs, a discounted penalty subtracts less than was gained and the
        anonset exceeds Wasabi's."""
        if depth > MAX_PENALTY_LEVELS:
            return 0.0
        key = (coin, current.id, depth, comp.key)
        if key not in self._penalties:
            self._penalties[key] = self._compute_penalty(coin, current, depth, comp)
        return self._penalties[key]

    def _compute_penalty(
        self, coin: str, current: Tx, depth: int, comp: _Composition
    ) -> float:
        g = self.graph
        assert current.round is not None
        tx = g.created_by(coin)
        contribution = 0.0
        if tx.type is TxType.COINJOIN and g.is_blind_output(coin):
            amount = g.output(coin).amount
            n = current.round.foreign_from.get(tx.id, {}).get(amount, 0)
            contribution = n / _own_count(tx, amount)
        if not tx.inputs:
            return contribution
        branches = [
            (self._penalty(x, current, depth + 1, comp), g.output(x).amount)
            for x in tx.inputs
        ]
        worst = comp.penalty(branches)
        return contribution + worst

    def _round_stats(
        self, denomination: int | None, coordinator: str | None
    ) -> tuple[float, float] | None:
        if denomination is None:
            return None
        rounds = [
            tx.round
            for tx in self.graph.wallet.transactions
            if tx.round is not None
            and tx.round.coordinator == coordinator
            and denomination in tx.round.k
        ][-MATURITY_WINDOW:]
        if not rounds:
            return None
        k_avg = sum(r.k[denomination] for r in rounds) / len(rounds)
        foreign_avg = sum(r.foreign_inputs for r in rounds) / len(rounds)
        return k_avg, foreign_avg


def engine_for(
    wallet: Wallet, profile: Profile, engine: AnonsetEngine | None = None
) -> AnonsetEngine:
    """``engine`` when the caller already has one, or a new one.

    A given engine must have been built for this very wallet and profile:
    otherwise the rules would read one profile and the anonsets another,
    and nothing would say so.
    """
    if engine is None:
        return AnonsetEngine.for_wallet(wallet, profile)
    built = engine.graph.wallet
    if engine.profile != profile:
        raise ValueError(
            f"the engine is for profile {engine.profile.name!r}, not {profile.name!r}"
        )
    if built is not wallet and built != wallet:
        raise ValueError("the engine was built for another wallet")
    return engine


def _freeze(overrides: Mapping[str, OverrideKind]) -> _Frozen:
    return tuple(sorted(overrides.items()))


def _combine(outer: _Frozen, inner: Mapping[str, OverrideKind]) -> _Frozen:
    """Union of two override sets; NULLIFY wins over PAIR."""
    merged = dict(outer)
    for rnd, kind in inner.items():
        if merged.get(rnd) is not OverrideKind.NULLIFY:
            merged[rnd] = kind
    return _freeze(merged)


def _own_count(tx: Tx, amount: int) -> int:
    return sum(1 for o in tx.outputs if o.own and o.amount == amount)


def _denomination(graph: AncestryGraph, coin: str) -> int | None:
    return graph.output(coin).amount if graph.is_blind_output(coin) else None
