"""Properties of the layered layout on random DAGs."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from thegreycow.core.presentation.layout import Layout, layered

Graph = tuple[list[str], list[tuple[str, str]]]


@st.composite
def dags(draw: st.DrawFn) -> Graph:
    """Edges only from an earlier node to a later one: always acyclic."""
    n = draw(st.integers(min_value=0, max_value=14))
    nodes = [f"n{i}" for i in range(n)]
    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
    chosen = draw(st.lists(st.sampled_from(pairs), max_size=30)) if pairs else []
    order = draw(st.permutations(nodes))
    return list(order), [(nodes[i], nodes[j]) for i, j in chosen]


@settings(max_examples=150, deadline=None)
@given(dags())
def test_layout_properties(graph: Graph) -> None:
    nodes, edges = graph
    lay = layered(nodes, edges)
    _check(lay, nodes, edges)
    assert layered(nodes, edges) == lay  # deterministic


def _check(lay: Layout, nodes: list[str], edges: list[tuple[str, str]]) -> None:
    assert set(lay.positions) == set(nodes)
    # No two slots (nodes or bends) share a point.
    points = [(p.x, p.y) for r in lay.routes.values() for p in r[1:-1]]
    points += [(p.x, p.y) for p in lay.positions.values()]
    assert len(points) == len(set(points))
    for u, v in edges:
        assert lay.layer[v] > lay.layer[u]
        route = lay.routes[(u, v)]
        assert route[0] == lay.positions[u] and route[-1] == lay.positions[v]
        ys = [p.y for p in route]
        assert ys == sorted(ys) and len(set(ys)) == len(ys)
    for u, v in edges:
        assert lay.layer[v] - lay.layer[u] == len(lay.routes[(u, v)]) - 1
