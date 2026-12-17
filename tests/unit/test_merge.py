from __future__ import annotations

import math
from typing import Any

import pytest
from scenario_loader import SCENARIO_DIR, load_scenario

from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.model.merge import OverrideKind, analyze
from thegreycow.core.privacy.anonset import AnonsetEngine, Observer
from thegreycow.core.privacy.params import STANDARD, STRICT, Profile
from thegreycow.wallet_file import parse


def scenario_engine(name: str, profile: str = "standard") -> AnonsetEngine:
    sc = load_scenario(SCENARIO_DIR / f"{name}.yaml")
    wf = sc.wallet_file
    return AnonsetEngine(AncestryGraph(wf.wallet), wf.profiles[profile])


@pytest.mark.parametrize(("profile", "expected"), [("standard", 7.3), ("strict", 5.5)])
def test_e03_sisters_use_k_pair(profile: str, expected: float) -> None:
    e = scenario_engine("E03", profile)
    structure = e.merge_structure(["m1", "m2"])
    assert structure.sister_rounds() == {"cj1"}
    assert structure.nullified_rounds() == frozenset()
    assert structure.overrides["m1"] == {"cj1": OverrideKind.PAIR}
    # Floor 35.3 / 2 = 17.65 (25.5 / 2 in strict); rule b gives less.
    assert math.isclose(e.merged_anonset(["m1", "m2"]), expected)


@pytest.mark.parametrize("profile", ["standard", "strict"])
def test_e05_intersection_nullifies_all_rounds(profile: str) -> None:
    e = scenario_engine("E05", profile)
    structure = e.merge_structure(["m1", "m2"])
    assert structure.nullified_rounds() == {"cjA", "m1-cj1", "cjB", "m2-cj1"}
    assert structure.sister_rounds() == frozenset()
    assert e.merged_anonset(["m1", "m2"]) == 1


def test_e02_toxic_change_nullifies_its_round() -> None:
    e = scenario_engine("E02")
    structure = e.merge_structure(["m1", "c1"])
    assert structure.overrides == {"m1": {"cj1": OverrideKind.NULLIFY}}
    assert e.merged_anonset(["m1", "c1"]) == 1


def test_e19_cluster_mate_nullifies_round() -> None:
    e = scenario_engine("E19")
    structure = e.merge_structure(["m1", "u2"])
    (link,) = structure.pairs
    assert link.anchors_u == {"u1"}
    assert structure.overrides == {"m1": {"cj1": OverrideKind.NULLIFY}}
    assert e.merged_anonset(["m1", "u2"]) == 1


@pytest.mark.parametrize(
    ("profile", "chain", "recipient"),
    [("standard", 69.8, 1.0), ("strict", 50.0, 1.0)],
)
def test_e06_unrelated_coins_only_get_the_floor(
    profile: str, chain: float, recipient: float
) -> None:
    e = scenario_engine("E06", profile)
    structure = e.merge_structure(["ch1", "mb"])
    assert not structure.pairs[0].linked
    assert structure.overrides == {}
    assert math.isclose(e.merged_anonset(["ch1", "mb"], Observer.CHAIN), chain)
    assert e.merged_anonset(["ch1", "mb"], Observer.RECIPIENT) == recipient


def test_e04b_three_rounds_floor() -> None:
    e = scenario_engine("E04b", "custom")
    assert math.isclose(e.merged_anonset(["k2m", "f2m"]), 104.45, rel_tol=1e-3)


def test_single_coin_merge_is_its_anonset() -> None:
    e = scenario_engine("E03")
    assert e.merged_anonset(["m1"]) == e.anonset("m1")


def wallet_engine(
    transactions: list[dict[str, Any]], profile: Profile = STANDARD
) -> AnonsetEngine:
    data = {
        "founders": [{"id": "F1", "class": "F2F-anon"}],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [{"id": "a", "amount": 300000, "founder": "F1"}],
            },
            *transactions,
        ],
    }
    return AnonsetEngine(AncestryGraph(parse(data).wallet), profile)


def coinjoin(tid: str, inp: str, outs: list[str], **extra: Any) -> dict[str, Any]:
    return {
        "id": tid,
        "type": "coinjoin",
        "k": {100000: 100},
        "foreign_inputs": 95,
        "inputs": [inp],
        "outputs": [{"id": o, "amount": 100000} for o in outs],
        **extra,
    }


def test_split_of_one_mixed_coin_reveals_nothing_about_its_round() -> None:
    e = wallet_engine(
        [
            coinjoin("cj1", "a", ["m"]),
            {
                "id": "split",
                "type": "normal",
                "inputs": ["m"],
                "outputs": [
                    {"id": "p", "amount": 50000},
                    {"id": "q", "amount": 49000},
                ],
            },
        ]
    )
    structure = e.merge_structure(["p", "q"])
    assert structure.overrides == {}
    # Both are m's anonset; the floor halves it.
    assert math.isclose(e.merged_anonset(["p", "q"]), e.anonset("m") / 2)


def test_remixed_sisters_pair_their_round_and_nullify_later_ones() -> None:
    e = wallet_engine(
        [
            coinjoin("cj1", "a", ["s1", "s2"], k_pair={100000: 10}),
            coinjoin("r2", "s1", ["t1"]),
            coinjoin("r3", "s2", ["t2"]),
        ]
    )
    structure = e.merge_structure(["t1", "t2"])
    assert structure.sister_rounds() == {"cj1"}
    assert structure.overrides["t1"] == {
        "cj1": OverrideKind.PAIR,
        "r2": OverrideKind.NULLIFY,
    }
    assert math.isclose(e.merged_anonset(["t1", "t2"]), 1 + 9 * 0.7)


def test_missing_k_pair_is_conservative() -> None:
    e = wallet_engine([coinjoin("cj1", "a", ["s1", "s2"])])
    assert e.merged_anonset(["s1", "s2"]) == 1


def test_nullify_wins_over_pair_across_pairs() -> None:
    e = wallet_engine(
        [
            coinjoin("cj1", "a", ["s1", "s2"], k_pair={100000: 10}),
            {
                "id": "cj1b",
                "type": "coinjoin",
                "k": {100000: 100},
                "foreign_inputs": 95,
                "inputs": ["s2"],
                "outputs": [{"id": "t2", "amount": 100000}],
            },
        ]
    )
    # (s1, t2): cj1 is a sister round, cj1b is nullified for t2.
    structure = analyze(e.graph, ["s1", "t2"])
    assert structure.overrides["t2"] == {
        "cj1": OverrideKind.PAIR,
        "cj1b": OverrideKind.NULLIFY,
    }


def test_normal_tx_output_inherits_the_merge_rules() -> None:
    e = wallet_engine(
        [
            coinjoin("cj1", "a", ["s1", "s2"], k_pair={100000: 10}),
            {
                "id": "consolidate",
                "type": "normal",
                "inputs": ["s1", "s2"],
                "outputs": [{"id": "z", "amount": 199000}],
            },
        ],
        STRICT,
    )
    before = e.graph.tx_index("consolidate")
    assert math.isclose(e.anonset("z"), e.merged_anonset(["s1", "s2"], before=before))
    assert math.isclose(e.anonset("z"), 1 + 9 * 0.5)


def test_overrides_never_raise_the_anonset() -> None:
    for name in ("E03", "E05", "E19", "E21"):
        sc = load_scenario(SCENARIO_DIR / f"{name}.yaml")
        graph = AncestryGraph(sc.wallet_file.wallet)
        for profile in sc.wallet_file.profiles.values():
            e = AnonsetEngine(graph, profile)
            for coin in graph.coins():
                rounds = graph.rounds(coin)
                for kind in OverrideKind:
                    over = dict.fromkeys(rounds, kind)
                    assert e.anonset_with(coin, over) <= e.anonset(coin) + 1e-9
