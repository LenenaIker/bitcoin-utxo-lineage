from __future__ import annotations

import math
from typing import Any

import pytest
from scenario_loader import SCENARIO_DIR, load_scenario

from thegreycow.core.model.domain import Founder, FounderClass, Group, Settings
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.anonset import AnonsetEngine, Observer
from thegreycow.core.privacy.cost import privacy_cost
from thegreycow.core.privacy.params import (
    MIX_FIELDS,
    STANDARD,
    MixTreatment,
    adjust,
    pair_sensitivity,
)
from thegreycow.wallet_file import parse

TOL = 0.01


STANDARD_COST = adjust(STANDARD, dict.fromkeys(MIX_FIELDS[:3], MixTreatment.COST))
"""Default profile with the mixing table: every pair of one group at its
cost."""


def cost_of(name: str, coins: list[str], profile: str) -> Any:
    sc = load_scenario(SCENARIO_DIR / f"{name}.yaml")
    wf = sc.wallet_file
    prof = STANDARD_COST if profile == "standard_cost" else wf.profiles[profile]
    engine = AnonsetEngine(AncestryGraph(wf.wallet), prof)
    return privacy_cost(engine, coins)


@pytest.mark.parametrize(
    ("name", "coins", "profile", "bits", "sats"),
    [
        ("E01", ["u1", "u2"], "standard", 0.0, 0),
        ("E03", ["m1", "m2"], "standard", 2.27, 4540),
        ("E05", ["m1", "m2"], "standard", 7.13, 14250),
        ("E05", ["m1", "m2"], "strict", 6.64, 132900),
        ("E06", ["ch1", "mb"], "standard", 2.14, 4275),
        ("E06", ["ch1", "mb"], "standard_cost", 7.14, 14280),
        ("E06", ["ch1", "mb"], "strict", 6.99, 139800),
        ("E09", ["unk2", "k1m"], "standard", 7.13, 14250),
        ("E09", ["unk2", "k1m"], "standard_cost", 12.13, 24260),
        ("E09", ["unk2", "k1m"], "strict", 11.64, 232800),
        ("E12", ["known", "anon"], "standard", 0.0, 0),
        ("E12", ["known", "anon"], "standard_cost", 7.0, 14000),
        ("E12", ["known", "anon"], "strict", 7.0, 140000),
        ("E13", ["a", "b"], "standard", 0.0, 0),
        ("E13", ["a", "b"], "standard_cost", 5.0, 10000),
        ("E13", ["a", "b"], "strict", 5.0, 100000),
        ("E14", ["kyc", "p2p"], "standard", 0.0, 0),
        ("E14", ["kyc", "p2p"], "standard_cost", 7.0, 14000),
        ("E14", ["kyc", "p2p"], "strict", 7.0, 140000),
        ("E04b", ["k2m", "f2m"], "custom", 1.4, 2800),
        # The mixed coin is what the merge with its toxic change spends.
        ("E02", ["m1", "c1"], "standard", 6.13, 12270),
    ],
)
def test_scenario_costs(
    name: str, coins: list[str], profile: str, bits: float, sats: float
) -> None:
    cost = cost_of(name, coins, profile)
    assert math.isclose(cost.bits, bits, rel_tol=TOL, abs_tol=TOL), cost.bits
    assert math.isclose(cost.sats, sats, rel_tol=TOL, abs_tol=1), cost.sats


def test_e06_worst_observer_is_the_recipient() -> None:
    cost = cost_of("E06", ["ch1", "mb"], "standard_cost")
    chain = cost.per_observer[Observer.CHAIN]
    assert math.isclose(chain.bits, 0.67, rel_tol=TOL)
    assert cost.worst.observer is Observer.RECIPIENT
    (link,) = cost.worst.links
    assert link.first_time
    assert math.isclose(link.bits, 5.0)


def test_e03_loss_details_for_the_explanation() -> None:
    cost = cost_of("E03", ["m1", "m2"], "standard")
    (loss,) = cost.worst.losses
    assert loss.founder == "K1"
    assert math.isclose(loss.anonset_before, 35.3)
    assert math.isclose(loss.anonset_after, 7.3)


def test_single_coin_costs_nothing() -> None:
    cost = cost_of("E05", ["m1"], "standard")
    assert cost.bits == 0


def test_warning_bits_are_added_to_every_observer() -> None:
    sc = load_scenario(SCENARIO_DIR / "E16.yaml")
    wf = sc.wallet_file
    engine = AnonsetEngine(AncestryGraph(wf.wallet), wf.profiles["strict"])
    cost = privacy_cost(engine, ["m2"], warning_bits=1.0)
    assert cost.bits == 1.0
    assert cost.sats == 20000


def F(cls: FounderClass, provider: str | None = None, fid: str = "x") -> Founder:
    return Founder(id=fid, cls=cls, provider=provider)


K = FounderClass


@pytest.mark.parametrize(
    ("f", "g", "settings", "expected"),
    [
        (F(K.KYC, "Kraken"), F(K.KYC, "Kraken"), Settings(), 0.1),
        (F(K.ID, "Acme"), F(K.ID, "Acme"), Settings(), 0.1),
        (F(K.KYC, "Kraken"), F(K.KYC, "Bitstamp"), Settings(), 0.3),
        (F(K.KYC, "Kraken"), F(K.ID, "Acme"), Settings(), 0.3),
        (F(K.UNK), F(K.KYC, "Kraken"), Settings(), 0.5),
        (F(K.F2F_ANON), F(K.F2F_ANON), Settings(), 0.5),
        (F(K.F2F_KNOWN), F(K.F2F_ANON), Settings(), 0.7),
        (F(K.MIN), F(K.F2F_ANON), Settings(), 0.7),
        (F(K.KYC, "Kraken"), F(K.F2F_ANON), Settings(), 1.0),
        (
            F(K.KYC, "Kraken"),
            F(K.P2P_TRACE),
            Settings(group_overrides={K.P2P_TRACE: Group.IDENTIFIED}),
            0.7,
        ),
    ],
)
def test_pair_sensitivity(
    f: Founder, g: Founder, settings: Settings, expected: float
) -> None:
    assert pair_sensitivity(f, g, settings) == expected
    assert pair_sensitivity(g, f, settings) == expected


def test_cluster_counts_as_an_existing_link() -> None:
    cost = cost_of("E19", ["m1", "u2"], "standard")
    (link,) = cost.worst.links
    assert not link.first_time
    assert link.bits == 0


def test_link_already_made_in_history_costs_less() -> None:
    data = {
        "founders": [
            {"id": "FA", "class": "F2F-anon"},
            {"id": "FB", "class": "F2F-anon"},
        ],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [
                    {"id": "a1", "amount": 100000, "founder": "FA"},
                    {"id": "a2", "amount": 100000, "founder": "FA"},
                ],
            },
            {
                "id": "d2",
                "type": "receive",
                "outputs": [
                    {"id": "b1", "amount": 100000, "founder": "FB"},
                    {"id": "b2", "amount": 100000, "founder": "FB"},
                ],
            },
            # FA and FB were already merged once, unmixed.
            {
                "id": "t1",
                "type": "normal",
                "inputs": ["a1", "b1"],
                "outputs": [{"id": "z", "amount": 199000}],
            },
        ],
    }
    engine = AnonsetEngine(AncestryGraph(parse(data).wallet), STANDARD)
    cost = privacy_cost(engine, ["a2", "b2"])
    (link,) = cost.worst.links
    assert not link.first_time
    assert link.bits == 0
    assert cost.bits == 0
