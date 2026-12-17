from __future__ import annotations

import math
from typing import Any

import pytest
from scenario_loader import load_all

from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.presentation.explain import fmt_number
from thegreycow.core.privacy.anonset import AnonsetEngine, Observer, intersect
from thegreycow.core.privacy.params import STANDARD, STRICT, Profile
from thegreycow.wallet_file import parse


def engine(
    transactions: list[dict[str, Any]], profile: Profile = STANDARD
) -> AnonsetEngine:
    data = {
        "founders": [
            {"id": "F1", "class": "F2F-anon"},
            {"id": "F2", "class": "F2F-anon"},
        ],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [{"id": "a", "amount": 300000, "founder": "F1"}],
            },
            {
                "id": "d2",
                "type": "receive",
                "outputs": [{"id": "b", "amount": 100000, "founder": "F2"}],
            },
            *transactions,
        ],
    }
    wf = parse(data)
    return AnonsetEngine(AncestryGraph(wf.wallet), profile)


def cj(
    tid: str,
    inputs: list[str],
    outputs: list[tuple[str, int]],
    k: int = 100,
    foreign: int = 99,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "id": tid,
        "type": "coinjoin",
        "k": {100000: k},
        "foreign_inputs": foreign,
        "inputs": inputs,
        "outputs": [{"id": i, "amount": amt} for i, amt in outputs],
        **extra,
    }


@pytest.mark.parametrize(
    ("profile", "m1", "m2"),
    [(STANDARD, 70.3, 139.6), (STRICT, 50.5, 100.0)],
)
def test_reference_coins(profile: Profile, m1: float, m2: float) -> None:
    e = engine(
        [cj("cj1", ["a"], [("x1", 100000)]), cj("cj2", ["x1"], [("x2", 100000)])],
        profile,
    )
    assert math.isclose(e.anonset("x1"), m1)
    assert math.isclose(e.anonset("x2"), m2)
    assert e.wasabi_anonset("x2") == 199


def test_intersect_floor() -> None:
    assert intersect([]) == 1
    assert intersect([40]) == 40
    assert intersect([40, 100]) == 20
    assert intersect([3, 100, 100]) == 1


def test_normal_tx_merges_and_recipient_sees_change() -> None:
    e = engine(
        [
            cj("cj1", ["a"], [("x1", 100000), ("chg", 199000)]),
            {
                "id": "pay",
                "type": "normal",
                "inputs": ["x1"],
                "outputs": [
                    {"id": "shop", "amount": 50000, "own": False},
                    {"id": "ch", "amount": 49000},
                ],
            },
            {
                "id": "self",
                "type": "normal",
                "inputs": ["ch", "b"],
                "outputs": [{"id": "z", "amount": 140000}],
            },
        ]
    )
    assert e.anonset("chg") == 1  # toxic change keeps the input's A
    assert math.isclose(e.anonset("ch", Observer.CHAIN), 70.3)
    assert e.anonset("ch", Observer.RECIPIENT) == 1
    assert e.wasabi_anonset("ch") == 1
    assert e.anonset("z") == 1  # min(70.3, 1) / 2, floored


def test_multi_input_coinjoin_starts_from_minimum() -> None:
    e = engine(
        [
            cj("cj1", ["a"], [("x1", 100000)]),
            cj("cj2", ["x1", "b"], [("y1", 100000), ("y2", 100000)], foreign=98),
        ]
    )
    # Start = min(70.3, 1) = 1; gain = 98 * 0.7 / 2 = 34.3.
    assert math.isclose(e.anonset("y1"), 35.3)
    # Wasabi: weighted average start (100 + 1) / 2, both inputs of 100000.
    assert math.isclose(e.wasabi_anonset("y1"), 50.5 + 49)


def test_penalty_stops_after_three_levels() -> None:
    rounds = [cj("r1", ["a"], [("c1", 100000)], k=10, foreign=9)]
    for i in range(2, 6):
        rounds.append(cj(f"r{i}", [f"c{i - 1}"], [(f"c{i}", 100000)], k=10, foreign=9))
    # The last round brings back 2 peers from r1 (4 levels back) and 1 from r2
    # (3 levels back): only the latter counts.
    rounds.append(
        cj(
            "r6",
            ["c5"],
            [("c6", 100000)],
            k=10,
            foreign=9,
            foreign_from={"r1": {100000: 2}, "r3": {100000: 1}},
        )
    )
    e = engine(rounds)
    before = e.anonset("c5")
    gain = 9 * 0.7
    assert math.isclose(e.anonset("c6"), before - 1 + gain)


def test_coinjoin_never_lowers_anonset() -> None:
    e = engine(
        [
            cj("r1", ["a"], [("c1", 100000)], k=10, foreign=9),
            cj(
                "r2",
                ["c1"],
                [("c2", 100000)],
                k=3,
                foreign=2,
                foreign_from={"r1": {100000: 2}},
            ),
        ]
    )
    assert e.anonset("c2") >= e.anonset("c1")


def test_maturity_unmixed_coin_has_no_estimate() -> None:
    e = engine([])
    m = e.maturity("a")
    assert m.rounds_left is None
    assert not m.remix_cost_warning


def test_tgc_never_exceeds_wasabi_on_coinjoin_outputs() -> None:
    """Invariant of the roadmap, over every coinjoin output of every fixture."""
    checked = 0
    for scenario in load_all():
        graph = AncestryGraph(scenario.wallet_file.wallet)
        for profile in scenario.wallet_file.profiles.values():
            e = AnonsetEngine(graph, profile)
            for coin in graph.coins():
                if graph.is_blind_output(coin):
                    for observer in Observer:
                        assert (
                            e.anonset(coin, observer) <= e.wasabi_anonset(coin) + 1e-9
                        )
                    checked += 1
    assert checked > 100


@pytest.mark.parametrize(
    ("value", "lang", "decimals", "text"),
    [(3900, "es", 0, "3.900"), (7.8, "es", 1, "7,8"), (3900, "en", 0, "3,900")],
)
def test_fmt_number(value: float, lang: str, decimals: int, text: str) -> None:
    assert fmt_number(value, lang, decimals) == text
