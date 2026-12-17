"""Most that can be sent in one transaction.

Three answers, each with its coins, the net amount (inputs less the fee of
a transaction without change) and its report:

- **without a Block**;
- **without a serious warning**: no Block and below Aviso fuerte (3 bits or
  more, the global severity table), the same threshold in every profile;
- **without any warning**: Permitir or Informativo only.

Beside them, the wallet's total and what is spendable in several
transactions (the coins that do not block alone).

The candidates are the selector's: coins that block alone are left out,
and so are those waiting for a confirmation (``Wallet.waiting_confirmation``);
our own unconfirmed change counts and is marked, so what the maximum shows
the selector finds in its second search. The search
is branch and bound over subsets of up to ``max_inputs`` coins, from the
largest amount down, re-evaluating each set exactly with ``evaluate_spend``
because some rules look at the whole set. A set is pruned when even its
largest possible extension cannot beat the best found. A pair that blocks
is never extended, nor is a set whose verdict already reaches the limit of
every answer it could still improve. Above ``ga_threshold`` candidates, a seeded genetic
search takes over, as in the selector; so does a branch and bound that
spends ``select.BNB_BUDGET`` evaluations without finishing, keeping what it found
(method ``bnb+ga``).

Both start from greedy sets per answer (``_Search.greedy``): the largest
coins first, keeping each one that leaves the set below the answer's
limit. It is quick even with many coins and raises the bound from the
first set; the genetic search starts from it, its variations and random
sets no larger than it instead of random sets of any size, which almost
always block. The search evaluates without sentences and
explains only the three answers. When the search did not finish, a polish
swaps one coin of each answer's set while that raises the net.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field, replace

import thegreycow.core.select as selector
from thegreycow.core.model.domain import Wallet
from thegreycow.core.presentation.explain import DEFAULT_LANG
from thegreycow.core.privacy.evaluate import Report
from thegreycow.core.privacy.params import Profile
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select import (
    DEFAULT_GA_THRESHOLD,
    Evaluator,
    SpendRequest,
    pair_matrix,
)
from thegreycow.core.select.budget import (
    BUDGET,
    GENERATIONS,
    POLISH,
    POPULATION,
    STALL,
    TOURNAMENT,
)
from thegreycow.core.select.fees import DUST, FeePlan, change_type, plan

SERIOUS = Verdict.STRONG_WARNING
"""From this verdict up a set does not count for the second answer."""
LIMITS = (Verdict.BLOCK, SERIOUS, Verdict.WARNING)
"""Answer ``i`` takes the sets whose verdict is below ``LIMITS[i]``."""


@dataclass(frozen=True)
class MaxResult:
    """One answer of the maximum: a set of coins spent whole to one output, without
    change."""

    coins: tuple[str, ...]
    gross: int
    """Sum of the inputs."""
    fee: int
    """Fee of the transaction with these inputs and one output, no change."""
    amount: int
    """What arrives: ``gross - fee``."""
    report: Report
    fees: FeePlan
    """The plan to build it with: ``fee`` and no change."""
    unconfirmed: tuple[str, ...] = ()
    """Coins of the set whose transaction is not confirmed yet."""


@dataclass(frozen=True)
class MaxSpend:
    """The most that can be sent in one transaction under three limits (no Block, no
    serious warning, no warning), with the wallet's totals."""

    no_block: MaxResult | None
    no_serious: MaxResult | None
    """Never above ``no_block``."""
    no_warning: MaxResult | None = None
    """Never above ``no_serious``."""
    total: int = 0
    """Sum of every coin of the wallet."""
    spendable: int = 0
    """Sum of the coins that do not block alone nor wait for a confirmation:
    what can be spent, maybe in several transactions."""
    excluded: dict[str, frozenset[str]] = field(default_factory=dict)
    """Coins left out because they block alone, with their rules."""
    left_out: tuple[str, ...] = ()
    """Spendable coins the user asked not to use (``tgc send --exclude``)."""
    waiting: tuple[str, ...] = ()
    """Coins left out until they confirm; one also in ``left_out`` is only
    there."""
    method: str = "bnb"
    evaluated: int = 0


def max_spend(
    wallet: Wallet,
    profile: Profile,
    feerate: float,
    destination: str | None = None,
    *,
    height: int | None = None,
    coins: Collection[str] | None = None,
    ga_threshold: int = DEFAULT_GA_THRESHOLD,
    seed: int = 0,
    lang: str = DEFAULT_LANG,
    exclude: Collection[str] = (),
) -> MaxSpend:
    """``coins`` limits the search to those coins (a pocket's maximum);
    ``total`` and ``spendable`` then refer to them too. Coins in ``exclude``
    are never used and do not count in ``total`` nor ``spendable``."""
    at = wallet.tip_height if height is None else height
    request = SpendRequest(
        amount=1, feerate=feerate, destination=destination, height=at
    )
    ev = Evaluator(wallet, profile, request, lang, explain=False)
    excluded: dict[str, frozenset[str]] = {}
    candidates: list[str] = []
    pool = sorted(ev.amounts if coins is None else set(coins) & set(ev.amounts))
    left_out = tuple(sorted(set(exclude) & set(pool)))
    pool = [c for c in pool if c not in left_out]
    waiting = tuple(c for c in pool if c in ev.waiting)
    for coin in pool:
        if coin in ev.waiting:
            continue
        report = ev.report([coin])
        if report.verdict is Verdict.BLOCK:
            excluded[coin] = report.rules
        else:
            candidates.append(coin)
    search = _Search(ev, wallet, profile.max_inputs)
    seeds = search.greedy(candidates)
    if len(candidates) <= ga_threshold:
        method = "bnb" if search.branch_and_bound(candidates) else "bnb+ga"
        if method == "bnb+ga":
            search.genetic(candidates, seed, seeds)
    else:
        search.genetic(candidates, seed, seeds)
        method = "ga"
    if method != "bnb":
        search.polish(candidates)
    evaluated = ev.evaluations
    explainer = Evaluator(wallet, profile, request, lang)
    best = [
        None if b is None else replace(b, report=explainer.report(b.coins))
        for b in search.best
    ]
    return MaxSpend(
        no_block=best[0],
        no_serious=best[1],
        no_warning=best[2],
        total=sum(ev.amounts[c] for c in pool),
        spendable=sum(ev.amounts[c] for c in candidates),
        excluded=excluded,
        left_out=left_out,
        waiting=waiting,
        method=method,
        evaluated=evaluated,
    )


def net_amount(ev: Evaluator, coins: Sequence[str]) -> tuple[int, int, int]:
    """Gross, fee and net of sending everything in ``coins`` to one output."""
    gross = sum(ev.amounts[c] for c in coins)
    fee = ev.min_fee(coins)
    return gross, fee, gross - fee


def sendable(ev: Evaluator, net: int) -> bool:
    """The single output must not be dust for the payment's script type."""
    return net >= DUST[ev.payment_type]


class _Search:
    """Keeps the best set for each answer (index 0: no Block; 1: no serious
    warning; 2: no warning). Ties go to fewer coins, then to the sorted coin
    ids."""

    def __init__(self, ev: Evaluator, wallet: Wallet, max_inputs: int) -> None:
        self.ev = ev
        self.wallet = wallet
        self.max_inputs = max_inputs
        self.best: list[MaxResult | None] = [None] * len(LIMITS)

    def floor(self, verdict: Verdict | None = None) -> int:
        """Below this net no set can improve any answer; with ``verdict``,
        any answer whose limit is above it (the others are out of reach of
        a set with that verdict and of its supersets)."""
        open_ = [
            b
            for b, limit in zip(self.best, LIMITS, strict=True)
            if verdict is None or verdict < limit
        ]
        if not open_:
            return 2**63
        if any(b is None for b in open_):
            return -1
        return min(b.amount for b in open_ if b is not None)

    def offer(self, coins: Sequence[str]) -> None:
        key = tuple(sorted(coins))
        gross, fee, net = net_amount(self.ev, key)
        if not sendable(self.ev, net):
            return
        rank = _rank(net, key)
        if all(b is not None and _rank(b.amount, b.coins) < rank for b in self.best):
            return  # cannot beat any answer: skip the exact evaluation
        report = self.ev.report(key)
        if report.verdict is Verdict.BLOCK:
            return
        result = MaxResult(
            key, gross, fee, net, report, self._plan(key, net), self._unconfirmed(key)
        )
        for i, limit in enumerate(LIMITS):
            current = self.best[i]
            if report.verdict < limit and (current is None or _better(result, current)):
                self.best[i] = result

    def _plan(self, coins: Sequence[str], net: int) -> FeePlan:
        ev = self.ev
        types = [ev.types[c] for c in coins]
        fees = plan(
            [ev.amounts[c] for c in coins],
            types,
            net,
            feerate=ev.request.feerate,
            payment=ev.payment_type,
            change=change_type(ev.payment_type, ev.request.change_types, types),
            long_term_feerate=ev.long_term,
        )
        assert fees.change == 0, "the whole amount goes to the payment"
        return fees

    def _unconfirmed(self, coins: Sequence[str]) -> tuple[str, ...]:
        return tuple(c for c in coins if c in self.ev.unconfirmed)

    def greedy(self, candidates: Sequence[str]) -> list[list[list[str]]]:
        """Greedy sets per answer, largest coins first: a coin joins when
        it raises the net and the set stays below the answer's limit. Two
        per answer: one grown from the stricter answer's set (a set below
        Aviso is also below Aviso fuerte) and, when that one fills
        ``max_inputs``, one from nothing: the stricter coins may have taken
        the room."""
        coins = sorted(candidates, key=lambda c: (-self.ev.amounts[c], c))
        seeds: list[list[list[str]]] = [[] for _ in LIMITS]
        nested: list[str] = []
        for answer in reversed(range(len(LIMITS))):
            nested = self._grow(coins, nested, answer)
            full = len(nested) >= self.max_inputs
            fresh = self._grow(coins, [], answer) if full else []
            for chosen in (nested, fresh):
                if chosen and chosen not in seeds[answer]:
                    self.offer(chosen)
                    seeds[answer].append(chosen)
        return seeds

    def _grow(self, coins: Sequence[str], chosen: list[str], answer: int) -> list[str]:
        ev = self.ev
        chosen = list(chosen)
        net = net_amount(ev, chosen)[2] if chosen else 0
        for coin in coins:
            if len(chosen) >= self.max_inputs:
                break
            if coin in chosen:
                continue
            trial = [*chosen, coin]
            trial_net = net_amount(ev, trial)[2]
            if trial_net <= net or not sendable(ev, trial_net):
                continue
            if ev.report(trial).verdict < LIMITS[answer]:
                chosen, net = trial, trial_net
        return chosen

    def polish(self, candidates: Sequence[str]) -> None:
        """Swap one coin of each answer's set for another while that raises
        the net, within ``POLISH`` more work. Only after a search
        that did not finish: a finished branch and bound is exact."""
        ev = self.ev
        budget = ev.work + POLISH
        done: set[tuple[str, ...]] = set()
        while ev.work < budget:
            todo = [b for b in self.best if b is not None and b.coins not in done]
            if not todo:
                return
            current = todo[0]
            done.add(current.coins)
            rest = [c for c in candidates if c not in current.coins]
            for out in current.coins:
                for into in rest:
                    if ev.work >= budget:
                        return
                    if ev.amounts[into] <= ev.amounts[out]:
                        continue  # the swap cannot raise the net
                    self.offer([*(c for c in current.coins if c != out), into])

    def branch_and_bound(self, candidates: Sequence[str]) -> bool:
        """False when it stopped at ``select.BNB_BUDGET`` evaluations."""
        ev = self.ev
        limit = ev.evaluations + selector.BNB_BUDGET
        coins = sorted(candidates, key=lambda c: (-ev.amounts[c], c))
        if not coins:
            return True
        _, blocked = pair_matrix(ev, coins)
        amounts = [ev.amounts[c] for c in coins]

        class _Spent(Exception):
            pass

        def visit(start: int, chosen: list[str], total: int) -> None:
            for i in range(start, len(coins)):
                if ev.evaluations > limit:
                    raise _Spent
                coin = coins[i]
                if any(frozenset((coin, c)) in blocked for c in chosen):
                    continue
                new = [*chosen, coin]
                new_total = total + amounts[i]
                room = self.max_inputs - len(new)
                # The fee only grows with more inputs, and the next coins
                # are the largest left: no superset of ``new`` nets more.
                bound = new_total + sum(amounts[i + 1 : i + 1 + room]) - ev.min_fee(new)
                if bound <= self.floor():
                    continue
                self.offer(new)
                # Adding a coin never lowers the verdict (tested in
                # tests/properties): the supersets of ``new`` can only
                # improve the answers its verdict is still below.
                if room > 0 and bound > self.floor(ev.report(new).verdict):
                    visit(i + 1, new, new_total)

        try:
            visit(0, [], 0)
        except _Spent:
            return False
        return True

    def genetic(
        self,
        candidates: Sequence[str],
        seed: int,
        seeds: Sequence[Sequence[Sequence[str]]] = (),
    ) -> None:
        """``seeds[answer]`` holds that answer's greedy sets: half the first
        population is those sets and variations of them, the other half
        random sets no larger. Without them, random sets of up to
        ``max_inputs`` coins."""
        rng = random.Random(seed)
        coins = list(candidates)
        n = len(coins)
        if n == 0:
            return
        index = {c: i for i, c in enumerate(coins)}
        end = self.ev.work + BUDGET
        for answer in range(len(LIMITS)):
            fitness = self._fitness(coins, answer)
            starts = [
                frozenset(index[c] for c in s if c in index)
                for s in (seeds[answer] if answer < len(seeds) else [])
            ]
            starts = [s for s in starts if s]
            # Half the first population varies the seeds; the other half is
            # random sets no larger than them (or than ``max_inputs``).
            size = max(map(len, starts)) if starts else self.max_inputs
            population = list(starts)
            while starts and len(population) < POPULATION // 2:
                start = starts[len(population) % len(starts)]
                population.append(_vary(rng, start, n, self.max_inputs))
            while len(population) < POPULATION:
                population.append(_random_set(rng, n, min(size, self.max_inputs)))
            best = max(map(fitness, population))
            stalled = 0
            limit = self.ev.work + (end - self.ev.work) // (len(LIMITS) - answer)
            for _ in range(GENERATIONS):
                if self.ev.work >= limit:
                    break
                scored = sorted(population, key=fitness, reverse=True)
                elite = scored[: POPULATION // 4]
                children = list(elite)
                while len(children) < POPULATION:
                    a = max(rng.sample(scored, TOURNAMENT), key=fitness)
                    b = max(rng.sample(scored, TOURNAMENT), key=fitness)
                    child = {i for i in a | b if rng.random() < 0.5}
                    for i in range(n):
                        if rng.random() < 1 / n:
                            child ^= {i}
                    while len(child) > self.max_inputs:
                        child.discard(rng.choice(sorted(child)))
                    if child:
                        children.append(frozenset(child))
                population = children
                now = max(map(fitness, population))
                stalled = 0 if now > best else stalled + 1
                best = max(best, now)
                if stalled >= STALL:
                    break
            for individual in population:
                if fitness(individual) > -1:
                    self.offer([coins[i] for i in individual])

    def _fitness(
        self, coins: Sequence[str], answer: int
    ) -> Callable[[frozenset[int]], int]:
        memo: dict[frozenset[int], int] = {}

        def fitness(individual: frozenset[int]) -> int:
            if individual not in memo:
                chosen = [coins[i] for i in individual]
                _, _, net = net_amount(self.ev, chosen)
                report = self.ev.report(chosen)
                ok = report.verdict < LIMITS[answer]
                memo[individual] = net if ok and sendable(self.ev, net) else -1
            return memo[individual]

        return fitness


def _rank(amount: int, coins: Sequence[str]) -> tuple[int, int, tuple[str, ...]]:
    return (-amount, len(coins), tuple(coins))


def _better(a: MaxResult, b: MaxResult) -> bool:
    return _rank(a.amount, a.coins) < _rank(b.amount, b.coins)


def _random_set(rng: random.Random, n: int, max_inputs: int) -> frozenset[int]:
    size = rng.randint(1, min(max_inputs, n))
    return frozenset(rng.sample(range(n), size))


def _vary(
    rng: random.Random, start: frozenset[int], n: int, max_inputs: int
) -> frozenset[int]:
    """``start`` without a few of its coins and with a few others."""
    bits = {i for i in start if rng.random() >= 0.1}
    for _ in range(rng.randint(0, 2)):
        bits.add(rng.randrange(n))
    while len(bits) > max_inputs:
        bits.discard(rng.choice(sorted(bits)))
    return frozenset(bits or start)


def exhaustive(
    wallet: Wallet,
    profile: Profile,
    feerate: float,
    destination: str | None = None,
    *,
    height: int | None = None,
    lang: str = DEFAULT_LANG,
) -> MaxSpend:
    """Every subset of up to ``max_inputs`` coins: the reference for tests
    on small wallets (``max_spend`` must give the same)."""
    at = wallet.tip_height if height is None else height
    request = SpendRequest(
        amount=1, feerate=feerate, destination=destination, height=at
    )
    ev = Evaluator(wallet, profile, request, lang)
    search = _Search(ev, wallet, profile.max_inputs)
    coins = sorted(set(ev.amounts) - ev.waiting)
    for size in range(1, min(profile.max_inputs, len(coins)) + 1):
        for subset in itertools.combinations(coins, size):
            search.offer(subset)
    return MaxSpend(
        search.best[0],
        search.best[1],
        search.best[2],
        total=sum(ev.amounts.values()),
        method="exhaustive",
    )
