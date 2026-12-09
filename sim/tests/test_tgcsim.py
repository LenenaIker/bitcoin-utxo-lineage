"""Tests of the usage simulator."""

from __future__ import annotations

import random
import statistics
from dataclasses import replace

import pytest
from tgcsim import coordinator
from tgcsim.analyst import analyse
from tgcsim.behavior import Destination, draw_year
from tgcsim.metrics import measure, true_groups
from tgcsim.policies import POLICIES, WasabiAlone, profile_for
from tgcsim.scenario import CENTRAL, Scenario, sweep_scenarios
from tgcsim.world import Run, World, simulate

from thegreycow.core import FounderClass, Wallet, add_deposit, add_payment

SHORT = replace(CENTRAL, weeks=4)


def test_denominations_follow_wasabi() -> None:
    denoms = coordinator.standard_denominations(9_999, 1_000_000)
    assert denoms == sorted(denoms, reverse=True)
    assert min(denoms) == 10_000
    for d in (10_000, 13_122, 16_384, 19_683, 20_000, 50_000, 1_000_000):
        assert d in denoms
    assert 12_000 not in denoms


@pytest.mark.parametrize("total", [12_345, 250_000, 1_000_000, 7_654_321])
def test_decompose_keeps_every_sat(total: int) -> None:
    denoms = coordinator.standard_denominations(CENTRAL.min_output)
    split = coordinator.decompose(total, 2, CENTRAL, denoms)
    assert sum(split.equal) + split.change + split.fee == total
    assert len(split.equal) <= CENTRAL.max_outputs
    assert split.fee >= coordinator.round_fee(2, len(split.equal), CENTRAL.feerate)
    assert split.change == 0 or split.change >= CENTRAL.min_output


def test_k_and_input_target_match_popets() -> None:
    rng = random.Random(1)
    ks = [coordinator.draw_k(rng, CENTRAL, 1) for _ in range(20_000)]
    assert min(ks) == 5 and max(ks) <= 14
    assert statistics.mean(ks) == pytest.approx(8, abs=0.1)
    targets = [coordinator.input_target(rng, CENTRAL) for _ in range(20_000)]
    assert statistics.mean(targets) == pytest.approx(3.7, abs=0.1)  # 3.68


def _rounds_until_private(target: int, seed: int) -> int:
    """Rounds Wasabi alone needs for a second deposit (not the first one,
    which always takes two) until none of its coins is below the target."""
    sc = replace(CENTRAL, target=target, group_probability=0.0)
    w = World(sc, profile_for(target), seed, random.Random(seed))
    w.deposit(500_000, "F2F-anon")
    w.first_depth.clear()  # leave the first-deposit rule out of this test
    w.deposit(1_000_000, "F2F-anon")
    denoms = coordinator.standard_denominations(sc.min_output)
    policy = WasabiAlone()
    rounds = 0
    while rounds < 30:
        inputs = policy.round_inputs(w)
        if not inputs or not w.mix(inputs, denoms):
            break
        rounds += 1
    return rounds


def test_target_5_takes_about_one_round_and_10_more() -> None:
    """PoPETs 2026: with target 5 most sessions finish in the first round;
    target 10 always needs at least two."""
    five = [_rounds_until_private(5, s) for s in range(1, 21)]
    ten = [_rounds_until_private(10, s) for s in range(1, 21)]
    assert statistics.median(five) <= 2
    assert statistics.median(ten) >= 2
    assert statistics.mean(ten) > statistics.mean(five)


def test_first_deposit_needs_two_rounds() -> None:
    sc = replace(CENTRAL, target=5, group_probability=0.0)
    w = World(sc, profile_for(5), 1, random.Random(1))
    w.deposit(1_000_000, "KYC")
    denoms = coordinator.standard_denominations(sc.min_output)
    inputs = WasabiAlone().round_inputs(w)
    assert inputs
    assert w.mix(inputs, denoms)
    mixed = w.mixed_unspent()
    assert mixed and not any(w.wasabi_private(c) for c in mixed)


def test_same_seed_same_year_and_result() -> None:
    assert draw_year(SHORT, 3) == draw_year(SHORT, 3)
    a = simulate(SHORT, POLICIES["wasabi"], profile_for(SHORT.target), 3)
    b = simulate(SHORT, POLICIES["wasabi"], profile_for(SHORT.target), 3)
    assert a.world.wallet == b.world.wallet


def test_both_policies_live_the_same_year() -> None:
    """Common random numbers: the deposits do not depend on the policy."""
    runs = [simulate(SHORT, p, profile_for(SHORT.target), 5) for p in POLICIES.values()]
    amounts = [
        sorted(
            o.amount
            for t in r.world.wallet.transactions
            if t.type.value == "receive"
            for o in t.outputs
        )
        for r in runs
    ]
    assert amounts[0] == amounts[1]


def test_no_errors_one_class_merges_no_groups() -> None:
    sc = replace(
        SHORT.without_errors(),
        weeks=6,
        class_weights=(("F2F-anon", 1.0),),
        payee_class="F2F-anon",
    )
    for policy in POLICIES.values():
        row = measure(simulate(sc, policy, profile_for(sc.target), 2))
        assert row["cross_group_merges"] == 0
        assert row["group_errors"] == 0
        assert row["consolidations"] == 0


def _truth(wallet: Wallet, sc: Scenario = SHORT) -> dict[str, frozenset[str]]:
    world = World(sc, profile_for(sc.target), 0, random.Random(0), wallet=wallet)
    return true_groups(Run(world, draw_year(sc, 0), "test"))


def test_payment_change_takes_the_payee_group() -> None:
    w = Wallet(founders={}, transactions=())
    kyc = add_deposit(w, 300_000, FounderClass.KYC, "exchange")
    cash = add_deposit(kyc.wallet, 200_000, FounderClass.F2F_ANON)
    p2p = add_deposit(cash.wallet, 200_000, FounderClass.P2P_TRACE)
    w = p2p.wallet

    def change(coins: list[str], destination: Destination) -> frozenset[str]:
        paid = add_payment(w, coins, 50_000, fee=1_000, address=destination.value)
        own = [o.id for o in paid.wallet.transactions[-1].outputs if o.own]
        return _truth(paid.wallet)[own[0]]

    # The recipient saw the inputs: less traced origins tell it nothing new.
    assert change([cash.outputs[0]], Destination.KYC) == {"KYC"}
    assert change([cash.outputs[0]], Destination.SHOP) == {"KYC"}
    assert change([p2p.outputs[0]], Destination.SHOP) == {"KYC"}
    assert change([cash.outputs[0]], Destination.P2P) == {"P2P"}
    # More traced ones stay.
    assert change([kyc.outputs[0]], Destination.P2P) == {"KYC", "P2P"}
    # A send to the user's other wallet has no recipient.
    assert change([cash.outputs[0]], Destination.SELF) == {"cash"}
    # The truth follows what happened, not what the user declared.
    undeclared = replace(SHORT, declare_payees=False)
    paid = add_payment(w, [cash.outputs[0]], 50_000, fee=1_000, address="kyc")
    own = [o.id for o in paid.wallet.transactions[-1].outputs if o.own]
    assert _truth(paid.wallet, undeclared)[own[0]] == {"KYC"}


def test_analyst_links_common_inputs_and_names_kyc() -> None:
    w = Wallet(founders={}, transactions=())
    kyc = add_deposit(w, 300_000, FounderClass.KYC, "exchange")
    cash = add_deposit(kyc.wallet, 200_000, FounderClass.F2F_ANON)
    paid = add_payment(
        cash.wallet,
        [kyc.outputs[0], cash.outputs[0]],
        400_000,
        fee=1_000,
        address=Destination.SHOP.value,
    )
    exposure = analyse(paid.wallet)
    assert exposure.cross_group_clusters == 1
    assert exposure.identified_deposits == {"KYC": 1, "cash": 1}
    assert exposure.identified_unspent_sats == 99_000  # the change


def test_sweep_is_one_factor_at_a_time() -> None:
    configs = dict(sweep_scenarios())
    assert len(configs) == len(sweep_scenarios())  # unique names
    central = configs["t10-central"]
    for name, sc in configs.items():
        if not name.startswith("t10-") or name in ("t10-central", "t10-no-errors"):
            continue
        if "one-group" in name:
            continue  # its own base: one deposit class and one payee class
        changed = {k for k, v in sc.row().items() if central.row()[k] != v}
        assert len(changed) == 1, name
    assert "t5-group=0" not in configs  # no isolation at 5: nothing to ignore


def test_scenario_isolation_follows_wasabi_profiles() -> None:
    assert not Scenario(target=5).wasabi_isolation
    assert Scenario(target=10).wasabi_isolation
    assert profile_for(5).a_min == 5
    assert profile_for(10).a_min == 10
    assert profile_for(20).a_min == 20
