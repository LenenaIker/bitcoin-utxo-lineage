"""What happens to the wallet from outside, and when the user errs.

The deposits, payments and collector weeks come from their own random
stream, drawn once per seed, so both policies live the same year (common
random numbers): any difference comes from the policy, not from luck.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from enum import StrEnum

from tgcsim.scenario import Scenario


class Destination(StrEnum):
    KYC = "kyc"
    """An exchange that knows who the user is."""
    SHOP = "shop"
    P2P = "p2p"
    SELF = "self"
    """Another wallet of the user (the collector pattern)."""


@dataclass(frozen=True)
class Deposit:
    day: int
    amount: int
    cls: str


@dataclass(frozen=True)
class Payment:
    day: int
    amount: int
    destination: Destination
    toxic: bool
    """The user would also take an unmixed coin (the toxic change error)."""
    taproot: bool = False
    """The destination is a Taproot address."""


@dataclass(frozen=True)
class Year:
    deposits: tuple[Deposit, ...]
    payments: tuple[Payment, ...]
    collector_weeks: frozenset[int]


def draw_year(sc: Scenario, seed: int) -> Year:
    rng = random.Random(f"env-{seed}")
    deposits: list[Deposit] = []
    payments: list[Payment] = []
    collector: set[int] = set()
    classes = [c for c, _ in sc.class_weights]
    weights = [w for _, w in sc.class_weights]
    mu = math.log(sc.deposit_median)
    lo, hi = math.log(sc.payment_min), math.log(sc.payment_max)
    for week in range(sc.weeks):
        for _ in range(rng.choice(sc.deposits_per_week)):
            amount = round(rng.lognormvariate(mu, sc.deposit_sigma))
            amount = min(max(amount, sc.deposit_min), sc.deposit_max)
            cls = rng.choices(classes, weights)[0]
            deposits.append(Deposit(week * 7 + rng.randrange(7), amount, cls))
        if rng.random() < sc.payment_probability:
            amount = round(math.exp(rng.uniform(lo, hi)))
            r = rng.random()
            if r < sc.kyc_share:
                dest = Destination.KYC
            elif r < sc.kyc_share + (1 - sc.kyc_share) * sc.shop_share:
                dest = Destination.SHOP
            else:
                dest = Destination.P2P
            toxic = rng.random() < sc.toxic_probability
            payments.append(Payment(week * 7 + rng.randrange(7), amount, dest, toxic))
        if rng.random() < sc.collector_probability:
            collector.add(week)
    deposits.sort(key=lambda d: d.day)
    payments.sort(key=lambda p: p.day)
    # Script types come from a stream of their own, so the rest of the year
    # stays as it was.
    scripts = random.Random(f"script-{seed}")
    payments = [
        replace(p, taproot=scripts.random() < sc.taproot_destinations) for p in payments
    ]
    if sc.round_payment_share > 0:
        # Their own stream again: the rest of the year does not move.
        rounds = random.Random(f"round-{seed}")
        payments = [
            replace(p, amount=max(round(p.amount, -5), 100_000))
            if rounds.random() < sc.round_payment_share
            else p
            for p in payments
        ]
    return Year(tuple(deposits), tuple(payments), frozenset(collector))


def consolidation_delay(rng: random.Random, sc: Scenario) -> int:
    """Days from the round to the consolidation, front-loaded (ESORICS)."""
    spans = sc.consolidate_delay
    first, last, _ = rng.choices(spans, [w for _, _, w in spans])[0]
    return rng.randint(first, last)
