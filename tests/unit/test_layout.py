"""Layered layout of a DAG and the lineage tree."""

from __future__ import annotations

from dataclasses import replace
from itertools import pairwise

import pytest
from scenario_loader import SCENARIO_DIR, load_scenario

from thegreycow.core.model.graph import EdgeKind
from thegreycow.core.model.lineage import NodeKind, drawing_graph, lineage_tree, tx_key
from thegreycow.core.presentation.layout import Dummy, layered


def test_layers_follow_the_longest_path() -> None:
    lay = layered(
        ["a", "b", "c", "d"], [("a", "b"), ("b", "c"), ("a", "c"), ("c", "d")]
    )
    assert lay.layer == {"a": 0, "b": 1, "c": 2, "d": 3}
    # a -> c skips a layer: one bend, routed through it.
    assert any(isinstance(s, Dummy) for s in lay.layers[1])
    route = lay.routes[("a", "c")]
    assert len(route) == 3
    assert route[0] == lay.positions["a"] and route[-1] == lay.positions["c"]


def test_barycenter_removes_a_crossing() -> None:
    lay = layered(["a", "b", "c", "d"], [("a", "d"), ("b", "c")])
    assert lay.crossings == 0
    assert lay.positions["a"].x < lay.positions["b"].x
    assert lay.positions["d"].x < lay.positions["c"].x


def test_gaps_scale_the_coordinates() -> None:
    lay = layered(["a", "b", "c"], [("a", "b"), ("a", "c")], x_gap=10, y_gap=5)
    assert (
        lay.positions["b"].y == 5
        and abs(lay.positions["c"].x - lay.positions["b"].x) == 10
    )
    assert lay.height == 5 and lay.width == 10


@pytest.mark.parametrize(
    ("nodes", "edges", "error"),
    [
        (["a"], [("a", "z")], "unknown"),
        (["a"], [("a", "a")], "loop"),
        (["a", "b"], [("a", "b"), ("b", "a")], "cycle"),
    ],
)
def test_bad_graphs(nodes: list[str], edges: list[tuple[str, str]], error: str) -> None:
    with pytest.raises(ValueError, match=error):
        layered(nodes, edges)


def test_empty_graph() -> None:
    lay = layered([], [])
    assert lay.positions == {} and lay.width == 0 and lay.height == 0


# Unrelated parts are laid out apart.


def test_unrelated_parts_are_laid_out_apart() -> None:
    lay = layered(["a", "x", "b", "y"], [("a", "b"), ("x", "y")])
    assert lay.parts == (("a", "b"), ("x", "y"))
    left = {lay.positions[n].x for n in "ab"}
    right = {lay.positions[n].x for n in "xy"}
    assert max(left) < min(right)
    assert lay.crossings == 0


def test_parts_go_in_rows_for_the_aspect() -> None:
    nodes = [f"n{i}" for i in range(16)]
    one_row = layered(nodes, [])
    assert one_row.height == 0 and one_row.width == 15
    square = layered(nodes, [], aspect=1.0)
    assert square.width == square.height == 3
    assert len({(p.x, p.y) for p in square.positions.values()}) == 16
    wide = layered(nodes, [], aspect=4.0)
    assert wide.width > wide.height > 0


def test_a_source_sits_just_above_its_child() -> None:
    lay = layered(
        ["a", "b", "c", "d", "e"], [("a", "b"), ("b", "c"), ("c", "d"), ("e", "d")]
    )
    assert lay.layer["e"] == lay.layer["d"] - 1 == 2
    assert lay.layer["a"] == 0
    # Not a source: keeps the longest path.
    lay = layered(["a", "b", "c"], [("a", "b"), ("a", "c"), ("b", "c")])
    assert lay.layer == {"a": 0, "b": 1, "c": 2}


def test_coordinates_align_a_node_over_its_neighbours() -> None:
    chain = layered(["a", "b", "c"], [("a", "b"), ("b", "c")])
    assert len({p.x for p in chain.positions.values()}) == 1
    fork = layered(["a", "b", "c"], [("a", "b"), ("a", "c")])
    pos = fork.positions
    assert pos["a"].x == (pos["b"].x + pos["c"].x) / 2
    # A long edge runs straight through its bends.
    lay = layered(
        ["a", "b", "c", "d"], [("a", "b"), ("b", "c"), ("c", "d"), ("a", "d")]
    )
    bends = lay.routes[("a", "d")][1:-1]
    assert len(bends) == 2
    assert bends[0].x == bends[1].x


def test_coordinates_keep_every_row_apart() -> None:
    """Every row keeps its order with at least one slot between nodes."""
    sc = load_scenario(SCENARIO_DIR / "E02.yaml")
    wallet = sc.wallet_file.wallet
    nodes, edges = drawing_graph(lineage_tree(wallet, wallet.unspent()))
    lay = layered(nodes, edges)
    for row in lay.layers:
        xs = [lay.positions[s].x if isinstance(s, str) else None for s in row]
        known = [x for x in xs if x is not None]
        assert all(b - a >= 1 for a, b in pairwise(known))


def test_lineage_tree_of_a_scenario() -> None:
    sc = load_scenario(SCENARIO_DIR / "E02.yaml")
    wallet = sc.wallet_file.wallet
    coins = [o.id for t in wallet.transactions for o in t.outputs if o.own]
    for coin in coins:
        tree = lineage_tree(wallet, coin)
        ids = [n.coin for n in tree.nodes]
        assert ids[-1] == coin
        assert {e.parent for e in tree.edges} | {e.child for e in tree.edges} <= set(
            ids
        )
        lay = layered(ids, [(e.parent, e.child) for e in tree.edges])
        assert lay.layer[coin] == max(lay.layer.values())
    kinds = {n.kind for c in coins for n in lineage_tree(wallet, c).nodes}
    assert NodeKind.DEPOSIT in kinds and NodeKind.MIXED in kinds
    assert NodeKind.TOXIC in kinds
    edge_kinds = {e.kind for c in coins for e in lineage_tree(wallet, c).edges}
    assert edge_kinds == {EdgeKind.BLIND, EdgeKind.TRANSPARENT}


def test_deposits_carry_the_founder_name() -> None:
    sc = load_scenario(SCENARIO_DIR / "E01.yaml")
    wallet = sc.wallet_file.wallet
    coin = wallet.unspent()[0]
    (deposit,) = [
        n for n in lineage_tree(wallet, coin).nodes if n.kind is NodeKind.DEPOSIT
    ]
    assert deposit.founder is not None and "Kraken" in deposit.founder
    assert deposit.founder_class == "KYC"


def test_drawing_graph_goes_through_the_transactions() -> None:
    sc = load_scenario(SCENARIO_DIR / "E02.yaml")
    wallet = sc.wallet_file.wallet
    for coin in [o.id for t in wallet.transactions for o in t.outputs if o.own]:
        tree = lineage_tree(wallet, coin)
        nodes, edges = drawing_graph(tree)
        txs = {tx_key(tx.id) for tx in tree.txs}
        assert set(nodes) == {n.coin for n in tree.nodes} | txs
        # Every edge joins a coin and a transaction, never two coins.
        assert all((a in txs) != (b in txs) for a, b in edges)
        assert len(edges) == sum(len(t.inputs) + len(t.outputs) for t in tree.txs)
        lay = layered(nodes, edges)
        assert lay.layer[coin] == max(lay.layer.values())


def test_drawing_graph_needs_unambiguous_ids() -> None:
    wallet = load_scenario(SCENARIO_DIR / "E02.yaml").wallet_file.wallet
    tree = lineage_tree(wallet, wallet.unspent()[0])
    clash = replace(
        tree, nodes=(*tree.nodes, replace(tree.nodes[0], coin=tx_key(tree.txs[0].id)))
    )
    with pytest.raises(ValueError, match="transaction key"):
        drawing_graph(clash)


# A lineage tree of several coins.


def test_one_coin_reaches_only_itself() -> None:
    wallet = load_scenario(SCENARIO_DIR / "E02.yaml").wallet_file.wallet
    for coin in wallet.unspent():
        tree = lineage_tree(wallet, coin)
        assert tree.coins == (coin,)
        assert {n.reaches for n in tree.nodes} == {1}
        assert {t.reaches for t in tree.txs} <= {1}
        assert lineage_tree(wallet, [coin]) == tree


def test_several_coins_draw_the_union_and_count_what_they_share() -> None:
    wallet = load_scenario(SCENARIO_DIR / "E02.yaml").wallet_file.wallet
    coins = wallet.unspent()
    assert len(coins) >= 2
    singles = {c: lineage_tree(wallet, c) for c in coins}
    tree = lineage_tree(wallet, coins)
    assert tree.coins == tuple(coins)
    ids = [n.coin for n in tree.nodes]
    assert len(ids) == len(set(ids))
    assert set(ids) == {n.coin for t in singles.values() for n in t.nodes}
    for node in tree.nodes:
        assert node.reaches == sum(
            node.coin in {n.coin for n in t.nodes} for t in singles.values()
        )
    for tx in tree.txs:
        assert tx.reaches == sum(
            tx.id in {t.id for t in single.txs} for single in singles.values()
        )
    # Coins of E02 come out of the same round: it is drawn once and shared.
    assert any(tx.reaches > 1 for tx in tree.txs)
    nodes, edges = drawing_graph(tree)
    assert len(nodes) == len(set(nodes))
    lay = layered(nodes, edges)
    assert set(lay.positions) == set(nodes)


def test_lineage_tree_needs_a_coin_and_ignores_repeats() -> None:
    wallet = load_scenario(SCENARIO_DIR / "E02.yaml").wallet_file.wallet
    coin = wallet.unspent()[0]
    with pytest.raises(ValueError, match="at least one coin"):
        lineage_tree(wallet, [])
    assert lineage_tree(wallet, [coin, coin]) == lineage_tree(wallet, coin)
