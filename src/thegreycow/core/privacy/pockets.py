"""Pockets: the wallet split into groups of coins that can be spent together
without a Block.

A pocket has no limit of inputs: it says which coins can go together, not
what fits in one transaction. Each pocket also gives the most that can be
sent from it in one transaction (``max_spend`` limited to its coins). The
most of the whole wallet is still ``max_spend`` on every coin, never the
largest pocket's.

The split is a weighted graph colouring. Coins are nodes; a pair that blocks
is a hard edge; every other pair weighs the bits that joining them adds.
The objective is the fewest pockets, then the least internal cost (sum of
the pairs' bits), then a fixed tie-break by the order of the coins in the
wallet. Coins that share no compatible path never share a pocket, so each
connected component of compatible pairs is solved apart: exactly up to
``exact_limit`` coins, by DSatur with a local search above. Each pocket is
then evaluated whole, and split if a rule on the whole set blocks.

``partition`` is generic (strings, pairs and weights, no domain types), so
it can be reused and tested alone.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass

from thegreycow.core.model.domain import Group, Wallet
from thegreycow.core.model.genome import genome
from thegreycow.core.presentation.explain import DEFAULT_LANG
from thegreycow.core.privacy.evaluate import Report
from thegreycow.core.privacy.params import Profile
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select import Evaluator, SpendRequest
from thegreycow.core.select.maxspend import MaxResult, max_spend

EXACT_LIMIT = 12
"""Components up to this many coins are solved exactly."""
LOCAL_ROUNDS = 50
"""Upper bound of improving passes of the local search."""

Pair = frozenset[str]


@dataclass(frozen=True)
class Pocket:
    """Coins that can be spent together without a Block, with the verdict of spending
    them all and the most one transaction can send from them."""

    coins: tuple[str, ...]
    """In wallet order."""
    total: int
    bits: float
    """Internal cost: the sum of the bits each pair adds."""
    report: Report
    """The verdict of spending the whole pocket in one transaction."""
    max: MaxResult | None
    """The most that can be sent from it in one transaction, without a Block."""
    groups: tuple[Group, ...] = ()
    """Traceability groups of its coins (one, unless R1 is permissive)."""


@dataclass(frozen=True)
class Apart:
    """A coin that blocks alone (R0, R3), or that waits for a confirmation
    (``waiting``): in no pocket."""

    coin: str
    rules: frozenset[str]
    rounds_left: int | None = None
    waiting: bool = False


@dataclass(frozen=True)
class Pockets:
    """The wallet split into pockets, and the coins apart: those that block alone or
    wait for a confirmation."""

    pockets: tuple[Pocket, ...]
    """Largest total first."""
    apart: tuple[Apart, ...]
    method: str = "exact"
    """"exact" when every component was solved exactly, else "dsatur"."""

    def pocket_of(self, coin: str) -> int | None:
        """Index of the coin's pocket, or None if it is apart."""
        for i, pocket in enumerate(self.pockets):
            if coin in pocket.coins:
                return i
        return None


def pockets(
    wallet: Wallet,
    profile: Profile,
    feerate: float,
    *,
    height: int | None = None,
    exact_limit: int = EXACT_LIMIT,
    lang: str = DEFAULT_LANG,
) -> Pockets:
    """Split the wallet into pockets (see the module); ``feerate`` prices each pocket's
    maximum and ``height`` enables R9."""
    at = wallet.tip_height if height is None else height
    ev = Evaluator(
        wallet, profile, SpendRequest(amount=1, feerate=feerate, height=at), lang
    )
    order = list(ev.amounts)  # wallet order
    apart: list[Apart] = []
    coins: list[str] = []
    for coin in order:
        if coin in ev.waiting:
            apart.append(Apart(coin, frozenset(), waiting=True))
            continue
        report = ev.report([coin])
        if report.verdict is Verdict.BLOCK:
            left = None
            if "R3" in report.rules:
                left = ev.engine.maturity(coin).rounds_left
            apart.append(Apart(coin, report.rules, left))
        else:
            coins.append(coin)
    hard, weight = pair_costs(ev, coins)
    groups, exact = partition(coins, hard, weight, exact_limit=exact_limit)
    groups = _check_sets(groups, hard, weight, lambda g: ev.report(g))
    position = {c: i for i, c in enumerate(order)}
    built = []
    for group in groups:
        members = tuple(sorted(group, key=position.__getitem__))
        best = max_spend(
            wallet, profile, feerate, height=at, coins=members, lang=lang
        ).no_block
        built.append(
            Pocket(
                coins=members,
                total=sum(ev.amounts[c] for c in members),
                bits=internal_cost(members, weight),
                report=ev.report(members),
                max=best,
                groups=_groups(wallet, members, profile, ev),
            )
        )
    built.sort(key=lambda p: (-p.total, position[p.coins[0]]))
    return Pockets(tuple(built), tuple(apart), "exact" if exact else "dsatur")


def _groups(
    wallet: Wallet, coins: Sequence[str], profile: Profile, ev: Evaluator
) -> tuple[Group, ...]:
    found = {genome(wallet, c, profile, engine=ev.engine).group for c in coins}
    return tuple(sorted((g for g in found if g is not None), key=list(Group).index))


def pair_costs(
    ev: Evaluator, coins: Sequence[str]
) -> tuple[set[Pair], dict[Pair, float]]:
    """Pairs that block, and the bits every other pair adds to its coins
    spent alone (never negative)."""
    alone = {c: ev.report([c]).bits for c in coins}
    hard: set[Pair] = set()
    weight: dict[Pair, float] = {}
    for a, b in itertools.combinations(coins, 2):
        report = ev.report([a, b])
        key = frozenset((a, b))
        if report.verdict is Verdict.BLOCK:
            hard.add(key)
        else:
            weight[key] = max(0.0, report.bits - alone[a] - alone[b])
    return hard, weight


def internal_cost(coins: Sequence[str], weight: Mapping[Pair, float]) -> float:
    return sum(
        weight.get(frozenset(pair), 0.0) for pair in itertools.combinations(coins, 2)
    )


def partition(
    nodes: Sequence[str],
    hard: Collection[Pair],
    weight: Mapping[Pair, float],
    *,
    exact_limit: int = EXACT_LIMIT,
) -> tuple[list[list[str]], bool]:
    """Split ``nodes`` into the fewest groups with no hard pair inside, then
    with the least sum of the pairs' weights. Ties go to the first split in
    the order of ``nodes``. Returns the groups (in the order of their first
    node) and whether every component was solved exactly."""
    groups: list[list[str]] = []
    exact = True
    for component in components(nodes, hard):
        if len(component) <= exact_limit:
            groups.extend(_exact(component, hard, weight))
        else:
            exact = False
            groups.extend(_dsatur(component, hard, weight))
    index = {n: i for i, n in enumerate(nodes)}
    for g in groups:
        g.sort(key=index.__getitem__)
    groups.sort(key=lambda g: index[g[0]])
    return groups, exact


def components(nodes: Sequence[str], hard: Collection[Pair]) -> list[list[str]]:
    """Connected components of the graph of compatible (not hard) pairs."""
    parent = {n: n for n in nodes}

    def find(n: str) -> str:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for a, b in itertools.combinations(nodes, 2):
        if frozenset((a, b)) not in hard:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb, key=nodes.index)] = min(ra, rb, key=nodes.index)
    out: dict[str, list[str]] = {}
    for n in nodes:
        out.setdefault(find(n), []).append(n)
    return list(out.values())


def _added(node: str, group: Sequence[str], weight: Mapping[Pair, float]) -> float:
    return sum(weight.get(frozenset((node, g)), 0.0) for g in group)


def _fits(node: str, group: Sequence[str], hard: Collection[Pair]) -> bool:
    return all(frozenset((node, g)) not in hard for g in group)


def _exact(
    nodes: Sequence[str], hard: Collection[Pair], weight: Mapping[Pair, float]
) -> list[list[str]]:
    """Branch and bound over the splits: each node joins an earlier group or
    opens the next one, so every split is visited once."""
    best: list[tuple[int, float, list[list[str]]]] = []

    def visit(i: int, groups: list[list[str]], cost: float) -> None:
        if best and (len(groups), cost) >= best[0][:2]:
            return  # both only grow: this branch cannot win (ties: first)
        if i == len(nodes):
            best[:] = [(len(groups), cost, [list(g) for g in groups])]
            return
        node = nodes[i]
        for group in groups:
            if _fits(node, group, hard):
                group.append(node)
                visit(i + 1, groups, cost + _added(node, group[:-1], weight))
                group.pop()
        groups.append([node])
        visit(i + 1, groups, cost)
        groups.pop()

    visit(0, [], 0.0)
    return best[0][2]


def _dsatur(
    nodes: Sequence[str], hard: Collection[Pair], weight: Mapping[Pair, float]
) -> list[list[str]]:
    """DSatur (the node with most groups already among its conflicts first),
    each node into the fitting group that adds least, then a local search
    that moves single nodes while the split improves."""
    index = {n: i for i, n in enumerate(nodes)}
    conflicts = {n: {m for m in nodes if frozenset((n, m)) in hard} for n in nodes}
    group_of: dict[str, int] = {}
    groups: list[list[str]] = []
    while len(group_of) < len(nodes):
        node = min(
            (n for n in nodes if n not in group_of),
            key=lambda n: (
                -len({group_of[m] for m in conflicts[n] if m in group_of}),
                -len(conflicts[n]),
                index[n],
            ),
        )
        fitting = [i for i, g in enumerate(groups) if _fits(node, g, hard)]
        if fitting:
            target = min(fitting, key=lambda i: (_added(node, groups[i], weight), i))
            groups[target].append(node)
        else:
            target = len(groups)
            groups.append([node])
        group_of[node] = target
    return _local_search(nodes, groups, hard, weight)


def _local_search(
    nodes: Sequence[str],
    groups: list[list[str]],
    hard: Collection[Pair],
    weight: Mapping[Pair, float],
) -> list[list[str]]:
    for _ in range(LOCAL_ROUNDS):
        moved = False
        for node in nodes:
            home = next(g for g in groups if node in g)
            rest = [m for m in home if m != node]
            leave = _added(node, rest, weight)
            options = []
            for i, g in enumerate(groups):
                if g is home or not _fits(node, g, hard):
                    continue
                # Leaving a group of one removes a pocket: always better.
                gain = (1 if not rest else 0, leave - _added(node, g, weight))
                if gain > (0, 1e-9):
                    options.append((gain, -i, i))
            if options:
                _, _, target = max(options)
                home.remove(node)
                groups[target].append(node)
                groups = [g for g in groups if g]
                moved = True
        if not moved:
            break
    return groups


def _check_sets(
    groups: list[list[str]],
    hard: Collection[Pair],
    weight: Mapping[Pair, float],
    report: Callable[[Sequence[str]], Report],
) -> list[list[str]]:
    """Split every group that blocks when evaluated whole (rules on the set,
    not on pairs): its costliest coin moves to another group where the whole
    still does not block, or to a new one, until none blocks."""
    groups = [list(g) for g in groups]
    changed = True
    while changed:
        changed = False
        for group in groups:
            if len(group) < 2 or report(group).verdict is not Verdict.BLOCK:
                continue
            node = max(
                reversed(group),
                key=lambda n: _added(n, [m for m in group if m != n], weight),
            )
            group.remove(node)
            fitting = [
                g
                for g in groups
                if g is not group
                and _fits(node, g, hard)
                and report([*g, node]).verdict is not Verdict.BLOCK
            ]
            if fitting:
                min(fitting, key=lambda g: _added(node, g, weight)).append(node)
            else:
                groups.append([node])
            changed = True
            break
    return groups
