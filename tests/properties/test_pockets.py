"""Properties of pockets."""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from dataclasses import replace

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from properties.strategies import wallets
from thegreycow.core.model.domain import Founder, FounderClass, Output, Tx, TxType
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.params import STANDARD, STRICT, group_of
from thegreycow.core.privacy.pockets import internal_cost, partition, pockets
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select.maxspend import max_spend
from thegreycow.wallet_file import WalletFile

SETTINGS = settings(
    max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
PROFILES = st.sampled_from([STANDARD, STRICT])
NODES = [f"n{i}" for i in range(7)]


@st.composite
def graphs(
    draw: st.DrawFn,
) -> tuple[list[str], set[frozenset[str]], dict[frozenset[str], float]]:
    nodes = NODES[: draw(st.integers(1, len(NODES)))]
    hard: set[frozenset[str]] = set()
    weight: dict[frozenset[str], float] = {}
    for a, b in itertools.combinations(nodes, 2):
        if draw(st.booleans()):
            hard.add(frozenset((a, b)))
        else:
            weight[frozenset((a, b))] = float(draw(st.integers(0, 6)))
    return nodes, hard, weight


def splits(nodes: list[str]) -> Iterator[list[list[str]]]:
    if not nodes:
        yield []
        return
    first, rest = nodes[0], nodes[1:]
    for smaller in splits(rest):
        for i in range(len(smaller)):
            yield [*smaller[:i], [first, *smaller[i]], *smaller[i + 1 :]]
        yield [[first], *smaller]


def score(
    groups: list[list[str]], weight: dict[frozenset[str], float]
) -> tuple[int, float]:
    return len(groups), sum(internal_cost(g, weight) for g in groups)


def valid(groups: list[list[str]], hard: set[frozenset[str]]) -> bool:
    return all(
        frozenset(p) not in hard for g in groups for p in itertools.combinations(g, 2)
    )


@settings(max_examples=150, deadline=None)
@given(graphs())
def test_partition_matches_the_exhaustive_search(
    graph: tuple[list[str], set[frozenset[str]], dict[frozenset[str], float]],
) -> None:
    nodes, hard, weight = graph
    groups, exact = partition(nodes, hard, weight)
    assert exact and valid(groups, hard)
    assert sorted(n for g in groups for n in g) == sorted(nodes)
    best = min(score(s, weight) for s in splits(nodes) if valid(s, hard))
    assert score(groups, weight) == best


@settings(max_examples=150, deadline=None)
@given(graphs())
def test_the_heuristic_is_valid_and_never_better_than_exact(
    graph: tuple[list[str], set[frozenset[str]], dict[frozenset[str], float]],
) -> None:
    nodes, hard, weight = graph
    groups, exact = partition(nodes, hard, weight, exact_limit=0)
    assert not exact
    assert valid(groups, hard)
    assert sorted(n for g in groups for n in g) == sorted(nodes)
    assert score(groups, weight) >= score(partition(nodes, hard, weight)[0], weight)


@SETTINGS
@given(wallets(max_steps=6), PROFILES)
def test_every_spendable_coin_in_one_pocket_and_none_blocks(
    wf: WalletFile, profile: object
) -> None:
    result = pockets(wf.wallet, profile, 2.0)  # type: ignore[arg-type]
    again = pockets(wf.wallet, profile, 2.0)  # type: ignore[arg-type]
    assert result == again  # deterministic
    wallet_max = max_spend(wf.wallet, profile, 2.0).no_block  # type: ignore[arg-type]
    placed = [c for p in result.pockets for c in p.coins]
    assert len(placed) == len(set(placed))
    assert set(placed) | {a.coin for a in result.apart} == set(wf.wallet.unspent())
    for p in result.pockets:
        assert p.report.verdict is not Verdict.BLOCK
        if p.max is not None:
            assert wallet_max is not None and p.max.amount <= wallet_max.amount


@SETTINGS
@given(wallets(max_steps=6), PROFILES, st.integers(10_000, 3_000_000))
def test_a_deposit_of_a_new_group_leaves_the_other_pockets(
    wf: WalletFile, profile: object, value: int
) -> None:
    """A KYC deposit in a wallet with no other identified coin."""
    before = pockets(wf.wallet, profile, 2.0)  # type: ignore[arg-type]
    overrides = wf.wallet.settings.group_overrides
    identified = group_of(FounderClass.KYC, overrides)
    graph = AncestryGraph(wf.wallet)
    held = {f for c in wf.wallet.unspent() for f in graph.founders(c)}
    # The recipient of an undeclared payment is UNK: its change is identified
    # too.
    if any(group_of(wf.wallet.founder(f).cls, overrides) == identified for f in held):
        return
    founders = {**wf.wallet.founders, "NEW": Founder("NEW", FounderClass.KYC)}
    deposit = Tx("new-rx", TxType.RECEIVE, (), (Output("new", value, True, "NEW"),))
    wallet = replace(
        wf.wallet, founders=founders, transactions=(*wf.wallet.transactions, deposit)
    )
    after = pockets(wallet, profile, 2.0)  # type: ignore[arg-type]
    old = {p.coins for p in before.pockets}
    new = {p.coins for p in after.pockets}
    assert old <= new
    assert new - old == {("new",)}
