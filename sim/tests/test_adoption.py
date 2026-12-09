"""Tests of the small adoption run, with cases whose answer is known by hand."""

from __future__ import annotations

from dataclasses import replace

from tgcsim.adoption import (
    SCENARIO,
    Member,
    RoundOutput,
    anonsets,
    population,
    run,
    shared_round,
    summary,
)
from tgcsim.behavior import Year
from tgcsim.policies import POLICIES, profile_for
from tgcsim.world import Days, new_world

from thegreycow.core import FounderClass, add_consolidation

DENOM = 1_048_576


def _members(n: int) -> list[Member]:
    """``n`` Wasabi wallets with one deposit each, nothing else in their year."""
    out = []
    for i in range(n):
        policy = POLICIES["wasabi"]
        w = new_world(SCENARIO, policy, profile_for(10, "wasabi"), i)
        w.deposit(3 * DENOM, FounderClass.F2F_ANON.value)
        out.append(Member(w, policy, Days(Year((), (), frozenset()))))
    return out


def _round(members: list[Member], day: int = 0) -> list[RoundOutput]:
    registered = {i: list(m.world.unspent()) for i, m in enumerate(members)}
    denoms = [DENOM]
    return shared_round(members, registered, day, SCENARIO, denoms)


def _sets(
    members: list[Member], outputs: list[RoundOutput]
) -> dict[str, tuple[int, int]]:
    return {a.output.coin: (a.nominal, a.effective) for a in anonsets(members, outputs)}


def _spend_all(members: list[Member], outputs: list[RoundOutput], owner: int) -> None:
    w = members[owner].world
    own = [o.coin for o in outputs if o.owner == owner]
    w.wallet = add_consolidation(w.wallet, own, fee=300).wallet


def test_round_counts_every_wallet_and_nothing_spent_keeps_it() -> None:
    members = _members(4)
    outputs = _round(members)
    # Each wallet makes two outputs of the denomination and a change.
    assert sum(o.equal for o in outputs) == 8
    assert sum(not o.equal for o in outputs) == 4
    assert {v for v in _sets(members, outputs).values()} == {(8, 8)}
    tx = members[0].world.wallet.transactions[-1]
    assert tx.round is not None
    assert tx.round.k == {DENOM: 8}
    assert tx.round.foreign_inputs == 3


def test_spending_all_outputs_of_a_round_exposes_and_lowers_the_others() -> None:
    members = _members(4)
    outputs = _round(members)
    _spend_all(members, outputs, 0)
    sets = _sets(members, outputs)
    for o in outputs:
        if o.equal:
            assert sets[o.coin] == ((8, 1) if o.owner == 0 else (8, 6))


def test_leaving_the_change_out_exposes_nothing() -> None:
    members = _members(4)
    outputs = _round(members)
    w = members[0].world
    own = [o.coin for o in outputs if o.owner == 0 and o.equal]
    w.wallet = add_consolidation(w.wallet, own, fee=200).wallet
    assert {v for v in _sets(members, outputs).values()} == {(8, 8)}


def test_outputs_joined_through_another_coin_count_as_together() -> None:
    members = _members(3)
    outputs = _round(members)
    w = members[0].world
    a, b, change = [o.coin for o in outputs if o.owner == 0]
    first = add_consolidation(w.wallet, [a], fee=100)
    second = add_consolidation(first.wallet, [first.outputs[0], b, change], fee=100)
    w.wallet = second.wallet
    sets = _sets(members, outputs)
    assert sets[a] == (6, 1)
    assert {sets[o.coin] for o in outputs if o.equal and o.owner != 0} == {(6, 4)}


def test_round_needs_three_wallets() -> None:
    members = _members(2)
    assert _round(members) == []
    assert all(len(m.world.wallet.transactions) == 1 for m in members)


def test_adoption_splits_the_population_and_keeps_each_users_year() -> None:
    none = population(SCENARIO, 8, 0.0, 1)
    half = population(SCENARIO, 8, 0.5, 1)
    assert sum(m.tgc for m in none) == 0
    assert sum(m.tgc for m in half) == 4
    for a, b in zip(none, half, strict=True):
        assert a.days.year == b.days.year


def test_short_run_gives_rounds_and_a_summary() -> None:
    sc = replace(SCENARIO, weeks=2)
    members, outputs = run(0.5, 1, sc, wallets=10)
    assert outputs
    row = summary(members, outputs)
    assert 0 < row["all_ratio"] <= 1
    assert row["all_effective"] <= row["all_nominal"]
