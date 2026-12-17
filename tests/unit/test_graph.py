from __future__ import annotations

from typing import Any

import pytest
from scenario_loader import SCENARIO_DIR, load_scenario

from thegreycow.core.model.graph import AncestryGraph, EdgeKind
from thegreycow.wallet_file import parse


def graph_of(scenario: str) -> AncestryGraph:
    sc = load_scenario(SCENARIO_DIR / f"{scenario}.yaml")
    return AncestryGraph(sc.wallet_file.wallet)


def test_e02_edges_and_toxic_change() -> None:
    g = graph_of("E02")
    (edge,) = g.parents("m1")
    assert (edge.parent, edge.kind, edge.tx) == ("u1", EdgeKind.BLIND, "cj1")
    (edge,) = g.parents("c1")
    assert edge.kind is EdgeKind.TRANSPARENT
    assert g.is_toxic("c1")
    assert not g.is_toxic("m1")
    assert g.is_blind_output("m1")
    assert g.blind_hops("m1") == 1
    assert g.blind_hops("c1") == 0
    assert g.founders("m1") == g.founders("c1") == {"K1"}
    assert g.roots("c1") == {"u1"}


def test_e02_toxic_change_shares_cluster_with_input_not_with_mixed() -> None:
    g = graph_of("E02")
    assert g.same_cluster("c1", "u1")
    assert not g.same_cluster("m1", "u1")
    assert g.cluster("u1") == {"u1", "c1"}


def test_e03_sisters() -> None:
    g = graph_of("E03")
    assert g.sisters(["m1", "m2"]) == {"cj1": {"m1", "m2"}}
    assert g.sisters(["m1"]) == {}


def test_e05_intersection_structure() -> None:
    g = graph_of("E05")
    assert g.ancestors("m1") == {"u1", "m1a"}
    assert g.ancestors("m2") == {"u1", "c1", "m2a"}
    assert g.blind_hops("m1") == 2
    assert g.blind_hops("m2") == 2
    assert g.common_ancestors("m1", "m2") == {"u1"}
    assert g.lowest_common_ancestors("m1", "m2") == {"u1"}
    assert g.rounds("m1") == {"cjA", "m1-cj1"}
    assert g.rounds("m2") == {"cjB", "m2-cj1"}
    # Every blind hop of both coins lies below the common ancestor.
    assert g.blind_rounds_between("u1", "m1") == g.rounds("m1")
    assert g.blind_rounds_between("u1", "m2") == g.rounds("m2")
    assert g.blind_rounds_between("m1a", "m2") == frozenset()
    assert not g.same_cluster("m1", "m2")


def test_e06_payment_change() -> None:
    g = graph_of("E06")
    assert g.is_payment_change("ch1")
    assert not g.is_payment_change("mb")
    assert g.same_cluster("ch1", "ma")
    assert g.blind_hops("ch1") == 2
    assert "bc1qshop" in g.used_addresses()
    assert "shop" not in g.coins()


def test_e17_used_addresses() -> None:
    g = graph_of("E17")
    assert "bc1qshop" in g.used_addresses()
    assert "bc1qfresh" not in g.used_addresses()


def test_e18_unlabelled_root() -> None:
    g = graph_of("E18")
    assert g.founders("u1") == frozenset()
    assert g.unlabelled_roots("u1") == {"u1"}


def test_clusters_as_known_before_a_transaction() -> None:
    g = _wallet(
        [
            {
                "id": "t1",
                "type": "normal",
                "inputs": ["a", "b"],
                "outputs": [{"id": "z", "amount": 390000}],
            },
        ]
    )
    t1 = g.tx_index("t1")
    assert g.same_cluster("a", "b")
    assert not g.same_cluster("a", "b", before=t1)
    assert g.same_cluster("a", "b", before=t1 + 1)


def test_e19_cluster_by_shared_address() -> None:
    g = graph_of("E19")
    assert g.same_cluster("u1", "u2")
    (edge,) = g.parents("m1")
    assert g.same_cluster(edge.parent, "u2")
    assert not g.same_cluster("m1", "u2")


def _wallet(transactions: list[dict[str, Any]]) -> AncestryGraph:
    data = {
        "founders": [
            {"id": "F1", "class": "F2F-anon"},
            {"id": "F2", "class": "F2F-anon"},
        ],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [{"id": "a", "amount": 200000, "founder": "F1"}],
            },
            {
                "id": "d2",
                "type": "receive",
                "outputs": [{"id": "b", "amount": 200000}],
            },
            *transactions,
        ],
    }
    return AncestryGraph(parse(data).wallet)


def test_merge_takes_least_mixed_path_and_unions_cluster() -> None:
    g = _wallet(
        [
            {
                "id": "cj1",
                "type": "coinjoin",
                "k": {100000: 10},
                "foreign_inputs": 9,
                "inputs": ["a"],
                "outputs": [{"id": "m", "amount": 100000}],
            },
            {
                "id": "t1",
                "type": "normal",
                "inputs": ["m", "b"],
                "outputs": [{"id": "z", "amount": 290000}],
            },
        ]
    )
    assert g.blind_hops("z") == 0
    assert g.founders("z") == {"F1"}
    assert g.unlabelled_roots("z") == {"b"}
    assert g.same_cluster("m", "b")
    assert g.same_cluster("z", "m")
    assert not g.same_cluster("a", "m")
    assert g.descendants("a") == {"m", "z"}
    assert g.lowest_common_ancestors("z", "m") == {"m"}


def test_coinjoin_inputs_without_change_stay_in_separate_clusters() -> None:
    g = _wallet(
        [
            {
                "id": "cj1",
                "type": "coinjoin",
                "k": {100000: 10},
                "foreign_inputs": 8,
                "inputs": ["a", "b"],
                "outputs": [
                    {"id": "m1", "amount": 100000},
                    {"id": "m2", "amount": 100000},
                ],
            },
        ]
    )
    assert not g.same_cluster("a", "b")
    assert g.sisters(["m1", "m2"]) == {"cj1": {"m1", "m2"}}


def test_coinjoin_change_unites_its_inputs() -> None:
    g = _wallet(
        [
            {
                "id": "cj1",
                "type": "coinjoin",
                "k": {100000: 10},
                "foreign_inputs": 8,
                "inputs": ["a", "b"],
                "outputs": [
                    {"id": "m1", "amount": 100000},
                    {"id": "c", "amount": 199000},
                ],
            },
        ]
    )
    assert g.same_cluster("a", "b")
    assert g.cluster("c") == {"a", "b", "c"}


@pytest.mark.parametrize("coin", ["a", "b"])
def test_root_has_no_parents(coin: str) -> None:
    g = _wallet([])
    assert g.is_root(coin)
    assert g.parents(coin) == ()
    assert g.blind_hops(coin) == 0
