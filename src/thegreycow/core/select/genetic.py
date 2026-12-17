"""Genetic algorithm for wallets too large for branch and bound (design v2).

An individual is a bit vector over the candidate coins. Selection is a
tournament of 3, crossover is uniform with repair, mutation flips each bit
with probability 1/n, and a directed mutation removes the input whose
privacy cost alone is highest. Repair drops random coins above
``max_inputs`` and adds the largest missing coins until the amount is
reached. Fitness is the exact cost; infeasible or blocking sets score
infinity. The random generator is seeded, so results are reproducible.

The first population holds the ``seeds`` (the greedy sets of
``search.greedy``) and random sets no larger than the fewest coins that
reach the amount: a random set of any size is almost always too large, so
it blocks and costs more to evaluate. The search stops after ``STALL``
generations without
a better set or once it has spent ``BUDGET`` of work (``Evaluator.work``:
coins evaluated). Then a polish swaps or drops one coin of the best sets
while that lowers the cost, within ``POLISH`` more work.
"""

from __future__ import annotations

import random
from collections.abc import Sequence

from thegreycow.core.select.budget import (
    BUDGET,
    GENERATIONS,
    POLISH,
    POPULATION,
    STALL,
    TOURNAMENT,
)
from thegreycow.core.select.evaluator import Evaluator, Proposal
from thegreycow.core.select.search import merge

Bits = frozenset[int]
"""An individual: the indexes of the candidate coins it takes."""


def search(
    ev: Evaluator,
    candidates: Sequence[str],
    max_inputs: int,
    top: int,
    seed: int = 0,
    seeds: Sequence[Sequence[str]] = (),
) -> list[Proposal]:
    coins = sorted(candidates, key=lambda c: (-ev.amounts[c], c))
    n = len(coins)
    if n == 0:
        return []
    rng = random.Random(seed)
    single = [ev.report([c]).sats for c in coins]
    by_amount = list(range(n))  # already sorted by amount, largest first
    cache: dict[Bits, Proposal | None] = {}

    def proposal(g: Bits) -> Proposal | None:
        if g not in cache:
            cache[g] = ev.proposal(coins[i] for i in g) if g else None
        return cache[g]

    def fitness(g: Bits) -> float:
        p = proposal(g)
        return float("inf") if p is None else p.total

    def repair(bits: set[int]) -> Bits:
        while len(bits) > max_inputs:
            bits.discard(rng.choice(sorted(bits)))
        total = sum(ev.amounts[coins[i]] for i in bits)
        need = ev.request.amount + ev.min_fee(coins[i] for i in bits)
        for i in by_amount:
            if total >= need or len(bits) >= max_inputs:
                break
            if i not in bits:
                bits.add(i)
                total += ev.amounts[coins[i]]
                need = ev.request.amount + ev.min_fee(coins[j] for j in bits)
        return frozenset(bits)

    reach, total = 0, 0
    for i in by_amount:
        if reach >= max_inputs or total >= ev.request.amount:
            break
        reach += 1
        total += ev.amounts[coins[i]]
    index = {c: i for i, c in enumerate(coins)}

    def random_genome() -> Bits:
        size = rng.randint(1, max(1, min(max_inputs, n, reach)))
        return repair(set(rng.sample(range(n), size)))

    def tournament(pop: list[Bits]) -> Bits:
        return min(rng.sample(pop, min(TOURNAMENT, len(pop))), key=fitness)

    def crossover(a: Bits, b: Bits) -> Bits:
        bits = {i for i in a | b if (i in a and i in b) or rng.random() < 0.5}
        return repair(bits)

    def mutate(g: Bits) -> Bits:
        bits = {i for i in range(n) if (i in g) != (rng.random() < 1 / n)}
        if bits and rng.random() < 0.3:
            bits.discard(max(bits, key=lambda i: single[i]))  # directed
        return repair(bits)

    population = [
        repair({index[c] for c in s if c in index}) for s in seeds[:POPULATION]
    ]
    population += [random_genome() for _ in range(POPULATION - len(population))]
    best = min(map(fitness, population))
    stalled = 0
    limit = ev.work + BUDGET
    for _ in range(GENERATIONS):
        if ev.work >= limit:
            break
        elite = sorted(set(population), key=fitness)[: max(2, top)]
        children = [
            mutate(crossover(tournament(population), tournament(population)))
            for _ in range(POPULATION - len(elite))
        ]
        population = elite + children
        now = min(map(fitness, population))
        stalled = 0 if now < best else stalled + 1
        best = min(best, now)
        if stalled >= STALL:
            break

    # Polish: swap or drop one coin of each of the best sets while that
    # lowers the cost, within ``POLISH`` more work.
    budget = ev.work + POLISH
    done: set[Bits] = set()
    while ev.work < budget:
        feasible = [g for g, p in cache.items() if p is not None]
        found = sorted(feasible, key=fitness)[:top]
        todo = [g for g in found if g not in done]
        if not todo:
            break
        g = todo[0]
        done.add(g)
        for out in sorted(g):
            for into in [None, *range(n)]:
                if into in g or ev.work >= budget:
                    continue
                bits = set(g) - {out}
                if into is not None:
                    bits.add(into)
                if bits and len(bits) <= max_inputs:
                    fitness(frozenset(bits))

    return merge([p for p in cache.values() if p is not None], (), top)
