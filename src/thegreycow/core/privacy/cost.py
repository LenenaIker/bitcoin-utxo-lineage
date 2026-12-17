"""Privacy cost of spending a set of coins together.

For each observer::

    bits = sum_f sens(f) * dbits_f  +  E * link  +  warning_bits

    dbits_f = log2(A_before(f)) - log2(A(S))
        A_before(f): the largest anonset among the coins of S that carry f:
        the coin that hid f best is the one whose privacy the merge spends.
    link = sum over pairs (f, g) of founders of S:
        sens(f, g) * max(0, 1 / A(S) - already_linked(f, g))
        already_linked(f, g): the largest min(1 / A(c), 1 / A(d)) over coins
        c, d of the wallet's history in the same transparent cluster (c = d
        included) with f in c and g in d (0 if none: a first-time link).

The cost of the spend is the worst observer. Fees and change cost are left to
the selector (v0.2).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations

from thegreycow.core.model.domain import is_payee_founder, is_revelation_founder
from thegreycow.core.privacy.anonset import AnonsetEngine, Observer
from thegreycow.core.privacy.params import (
    LINK_BITS,
    SENSITIVITY,
)


@dataclass(frozen=True)
class FounderLoss:
    founder: str
    sensitivity: float
    anonset_before: float
    anonset_after: float

    @property
    def raw_bits(self) -> float:
        return math.log2(self.anonset_before / self.anonset_after)

    @property
    def bits(self) -> float:
        return self.sensitivity * self.raw_bits


@dataclass(frozen=True)
class Link:
    f: str
    g: str
    sensitivity: float
    p_after: float
    already_linked: float

    @property
    def first_time(self) -> bool:
        return self.already_linked == 0

    @property
    def bits(self) -> float:
        return (
            LINK_BITS * self.sensitivity * max(0.0, self.p_after - self.already_linked)
        )


@dataclass(frozen=True)
class ObserverCost:
    observer: Observer
    anonset_after: float
    losses: tuple[FounderLoss, ...]
    links: tuple[Link, ...]
    warning_bits: float

    # Cached: the Selector compares the same costs many times, and a set of
    # many founders has many links.
    @cached_property
    def loss_bits(self) -> float:
        return sum(x.bits for x in self.losses)

    @cached_property
    def link_bits(self) -> float:
        return sum(x.bits for x in self.links)

    @cached_property
    def bits(self) -> float:
        return self.loss_bits + self.link_bits + self.warning_bits


@dataclass(frozen=True)
class PrivacyCost:
    """The privacy cost of a spend per observer; ``bits`` and ``sats`` are those of the
    worst one."""

    per_observer: Mapping[Observer, ObserverCost]
    p_bit: int

    @property
    def worst(self) -> ObserverCost:
        # Ties go to the first observer in order (chain).
        return max(self.per_observer.values(), key=lambda c: c.bits)

    @property
    def bits(self) -> float:
        return self.worst.bits

    @property
    def sats(self) -> float:
        return self.bits * self.p_bit


def privacy_cost(
    engine: AnonsetEngine, coins: Sequence[str], warning_bits: float = 0.0
) -> PrivacyCost:
    coins = list(dict.fromkeys(coins))
    per_observer = {
        o: _observer_cost(engine, coins, o, warning_bits) for o in engine.observers
    }
    return PrivacyCost(per_observer=per_observer, p_bit=engine.profile.p_bit)


def _observer_cost(
    engine: AnonsetEngine, coins: list[str], observer: Observer, warning_bits: float
) -> ObserverCost:
    g = engine.graph
    wallet = g.wallet
    after = engine.merged_anonset(coins, observer)

    # The recipient of a payment (``payee_founder``) counts for the groups
    # (R1), not here: what it learns is the recipient observer's loss (R7),
    # and a pair with it would count that loss twice. Founders a strong trail
    # cut passed on count for the groups only too: the chain does not tie
    # them to the coin, so spending it teaches nothing about them
    # (``graph.linked_founders``). A
    # revelation counts for the leak only, which is who holds it.
    before: dict[str, float] = {}
    for coin in coins:
        a = engine.anonset(coin, observer)
        for f in g.linked_founders(coin):
            if is_revelation_founder(f) and observer is not Observer.LEAK:
                continue
            if not is_payee_founder(f):
                before[f] = max(before.get(f, 0.0), a)
    losses = tuple(
        FounderLoss(
            founder=f,
            sensitivity=SENSITIVITY[wallet.founder(f).cls],
            anonset_before=a,
            anonset_after=min(after, a),
        )
        for f, a in sorted(before.items())
    )

    links = [
        Link(
            f=f,
            g=h,
            sensitivity=engine.pair_sensitivity(f, h),
            p_after=1 / after,
            already_linked=engine.already_linked(f, h, observer),
        )
        for f, h in combinations(sorted(before), 2)
    ]
    return ObserverCost(
        observer=observer,
        anonset_after=after,
        losses=losses,
        links=tuple(links),
        warning_bits=warning_bits,
    )
