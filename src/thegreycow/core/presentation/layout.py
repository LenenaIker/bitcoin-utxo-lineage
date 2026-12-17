"""Layered drawing of a directed acyclic graph (a simplified Sugiyama method).

Generic: nodes are strings and edges pairs of them, with no wallet types, so
any interface (and any future network adapter) can use it. Steps:

1. **Parts**: every weakly connected part of the graph is laid out on its
   own, so unrelated parts never share a layer.
2. **Layers** by longest path from the sources: every edge goes down at
   least one layer. A source then moves down to just above its highest
   child, so a node with no parents sits next to what it feeds and not
   always in the first layer.
3. **Dummy nodes** on edges that skip layers, so they bend around the nodes
   instead of crossing them.
4. **Order** inside each layer by the barycenter of the neighbours in the
   layer above (downward sweeps) and below (upward sweeps), keeping the order
   with fewest crossings. Ties keep the current order, so the result only
   depends on the input order.
5. **Coordinates** by the method of Brandes and Köpf ("Fast and Simple
   Horizontal Coordinate Assignment", 2001): four alignments of every node
   with a median neighbour, compacted and balanced, so a node sits over its
   neighbours when it can and long edges run straight.
6. **Packing**: the parts go in rows, left to right in input order, with
   the row width chosen so the whole drawing comes close to ``aspect``.

Pure: standard library only.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations, pairwise

DEFAULT_SWEEPS = 8
SEPARATION = 1.0
"""Least horizontal distance between two slots of a layer, in slots."""


@dataclass(frozen=True)
class Point:
    """A point of the drawing."""

    x: float
    y: float


@dataclass(frozen=True)
class Dummy:
    """A bend of the long edge ``source -> target``, at step ``index``."""

    source: str
    target: str
    index: int


Slot = str | Dummy


@dataclass(frozen=True)
class Layout:
    """A layered drawing of a graph: where each node goes, the route of each edge and
    the size."""

    positions: Mapping[str, Point]
    """Centre of every node. The drawing starts at x = 0 and y = 0."""
    layer: Mapping[str, int]
    """Layer of every node inside its part (0 is the top of the part)."""
    routes: Mapping[tuple[str, str], tuple[Point, ...]]
    """Every edge as a polyline from its source to its target, through the
    bends of its dummy nodes."""
    layers: tuple[tuple[Slot, ...], ...]
    """Final order of each layer, dummies included: every layer of the first
    part, then every layer of the next one, and so on."""
    width: float
    height: float
    crossings: int
    parts: tuple[tuple[str, ...], ...] = ()
    """The weakly connected parts, in the order they were placed, each with
    its nodes in input order."""


@dataclass(frozen=True)
class _Part:
    """One part laid out on its own: x in slots from 0, layer per slot."""

    nodes: tuple[str, ...]
    rows: tuple[tuple[Slot, ...], ...]
    x: Mapping[Slot, float]
    chains: Mapping[tuple[str, str], tuple[Slot, ...]]
    crossings: int

    @property
    def width(self) -> float:
        return max(self.x.values(), default=0.0)

    @property
    def depth(self) -> int:
        return len(self.rows)


def layered(
    nodes: Iterable[str],
    edges: Iterable[tuple[str, str]],
    *,
    sweeps: int = DEFAULT_SWEEPS,
    x_gap: float = 1.0,
    y_gap: float = 1.0,
    aspect: float | None = None,
) -> Layout:
    """Layered drawing of a directed acyclic graph (see the module); ``sweeps`` passes
    to reduce the crossings. ``aspect`` is the wished width / height of the whole
    drawing when it has several parts; ``None`` puts them all in one row."""
    order = list(dict.fromkeys(nodes))
    known = set(order)
    links = list(dict.fromkeys(edges))
    for u, v in links:
        if u not in known or v not in known:
            raise ValueError(f"edge {u} -> {v} has an unknown node")
        if u == v:
            raise ValueError(f"edge {u} -> {v} is a loop")
    level = _pull_sources(order, links, _levels(order, links))
    parts = [
        _lay_part(part, [e for e in links if e[0] in members], level, sweeps)
        for part in _weak_parts(order, links)
        for members in [set(part)]
    ]
    offsets = _pack(
        [(p.width * x_gap, (p.depth - 1) * y_gap) for p in parts],
        x_gap,
        y_gap,
        aspect,
    )
    point: dict[Slot, Point] = {}
    layer: dict[str, int] = {}
    for part, (dx, dy) in zip(parts, offsets, strict=True):
        for i, row in enumerate(part.rows):
            for slot in row:
                point[slot] = Point(dx + part.x[slot] * x_gap, dy + i * y_gap)
                if isinstance(slot, str):
                    layer[slot] = i
    routes = {
        e: tuple(point[s] for s in chain)
        for p in parts
        for e, chain in p.chains.items()
    }
    return Layout(
        positions={n: point[n] for n in order},
        layer={n: layer[n] for n in order},
        routes={e: routes[e] for e in links},
        layers=tuple(row for p in parts for row in p.rows),
        width=max((q.x for q in point.values()), default=0.0),
        height=max((q.y for q in point.values()), default=0.0),
        crossings=sum(p.crossings for p in parts),
        parts=tuple(p.nodes for p in parts),
    )


def _levels(order: Sequence[str], links: Sequence[tuple[str, str]]) -> dict[str, int]:
    """Longest path from a source, by Kahn's algorithm; fails on a cycle."""
    preds: dict[str, list[str]] = {n: [] for n in order}
    succs: dict[str, list[str]] = {n: [] for n in order}
    for u, v in links:
        preds[v].append(u)
        succs[u].append(v)
    waiting = {n: len(preds[n]) for n in order}
    ready = [n for n in order if waiting[n] == 0]
    level = dict.fromkeys(ready, 0)
    done = 0
    while ready:
        node = ready.pop(0)
        done += 1
        for nxt in succs[node]:
            level[nxt] = max(level.get(nxt, 0), level[node] + 1)
            waiting[nxt] -= 1
            if waiting[nxt] == 0:
                ready.append(nxt)
    if done != len(order):
        raise ValueError("the graph has a cycle")
    return level


def _pull_sources(
    order: Sequence[str], links: Sequence[tuple[str, str]], level: dict[str, int]
) -> dict[str, int]:
    """Every source with children just above the highest of them."""
    has_parent = {v for _, v in links}
    children: dict[str, list[int]] = {}
    for u, v in links:
        children.setdefault(u, []).append(level[v])
    return {
        n: min(children[n]) - 1 if n not in has_parent and n in children else level[n]
        for n in order
    }


def _weak_parts(
    order: Sequence[str], links: Sequence[tuple[str, str]]
) -> list[list[str]]:
    """The weakly connected parts, by their first node in ``order``, each in
    ``order``."""
    parent = {n: n for n in order}

    def find(n: str) -> str:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    rank = {n: i for i, n in enumerate(order)}
    for u, v in links:
        a, b = find(u), find(v)
        if a != b:
            # The root is the earliest node, so the parts keep input order.
            if rank[b] < rank[a]:
                a, b = b, a
            parent[b] = a
    parts: dict[str, list[str]] = {}
    for n in order:
        parts.setdefault(find(n), []).append(n)
    return list(parts.values())


def _lay_part(
    order: Sequence[str],
    links: Sequence[tuple[str, str]],
    level: Mapping[str, int],
    sweeps: int,
) -> _Part:
    top = min(level[n] for n in order)
    depth = max(level[n] for n in order) - top + 1
    rows: list[list[Slot]] = [[] for _ in range(depth)]
    for node in order:
        rows[level[node] - top].append(node)
    chains: dict[tuple[str, str], tuple[Slot, ...]] = {}
    segments: list[tuple[Slot, Slot]] = []
    for u, v in links:
        chain: list[Slot] = [u]
        for i in range(1, level[v] - level[u]):
            dummy = Dummy(u, v, i)
            rows[level[u] - top + i].append(dummy)
            chain.append(dummy)
        chain.append(v)
        chains[(u, v)] = tuple(chain)
        segments.extend(pairwise(chain))

    above: dict[Slot, list[Slot]] = {s: [] for row in rows for s in row}
    below: dict[Slot, list[Slot]] = {s: [] for row in rows for s in row}
    for a, b in segments:
        below[a].append(b)
        above[b].append(a)

    best = [list(r) for r in rows]
    best_count = _crossings(best, segments)
    for sweep in range(sweeps):
        if best_count == 0:
            break
        if sweep % 2 == 0:
            for i in range(1, depth):
                rows[i] = _by_barycenter(rows[i], rows[i - 1], above)
        else:
            for i in range(depth - 2, -1, -1):
                rows[i] = _by_barycenter(rows[i], rows[i + 1], below)
        count = _crossings(rows, segments)
        if count < best_count:
            best, best_count = [list(r) for r in rows], count

    return _Part(
        nodes=tuple(order),
        rows=tuple(tuple(r) for r in best),
        x=_coordinates(best, above, below),
        chains=chains,
        crossings=best_count,
    )


def _by_barycenter(
    row: Sequence[Slot],
    reference: Sequence[Slot],
    neighbours: Mapping[Slot, list[Slot]],
) -> list[Slot]:
    where = {s: i for i, s in enumerate(reference)}
    current = {s: i for i, s in enumerate(row)}

    def key(slot: Slot) -> tuple[float, int]:
        near = [where[n] for n in neighbours[slot] if n in where]
        bary = sum(near) / len(near) if near else float(current[slot])
        return (bary, current[slot])

    return sorted(row, key=key)


def _crossings(
    rows: Sequence[Sequence[Slot]], segments: Sequence[tuple[Slot, Slot]]
) -> int:
    where: dict[Hashable, int] = {s: i for row in rows for i, s in enumerate(row)}
    total = 0
    for (a1, b1), (a2, b2) in combinations(segments, 2):
        if (where[a1] - where[a2]) * (where[b1] - where[b2]) < 0:
            total += 1
    return total


# Brandes and Köpf, with the block graph compaction of their 2020 erratum
# (Brandes, Walter and Zink), which is also what dagre does.

Conflicts = set[frozenset[Slot]]


def _coordinates(
    rows: Sequence[Sequence[Slot]],
    above: Mapping[Slot, list[Slot]],
    below: Mapping[Slot, list[Slot]],
) -> dict[Slot, float]:
    """x of every slot, in slots, from 0; the order of every row is kept and
    two slots of a row are at least ``SEPARATION`` apart."""
    if not any(rows):
        return {}
    conflicts = _type1_conflicts(rows, above)
    runs: list[dict[Slot, float]] = []
    lefts: list[bool] = []
    for downward in (True, False):
        layering = list(rows) if downward else list(reversed(rows))
        neighbours = above if downward else below
        for left in (True, False):
            ordered = [list(r) if left else list(reversed(r)) for r in layering]
            root = _align(ordered, neighbours, conflicts)
            xs = _compact(ordered, root)
            runs.append(xs if left else {s: -x for s, x in xs.items()})
            lefts.append(left)
    narrowest = min(runs, key=lambda xs: max(xs.values()) - min(xs.values()))
    low, high = min(narrowest.values()), max(narrowest.values())
    for i, xs in enumerate(runs):
        delta = low - min(xs.values()) if lefts[i] else high - max(xs.values())
        runs[i] = {s: x + delta for s, x in xs.items()}
    x: dict[Slot, float] = {}
    for s in runs[0]:
        values = sorted(xs[s] for xs in runs)
        x[s] = (values[1] + values[2]) / 2
    # The balance takes medians slot by slot, which may bring two slots of a
    # row closer than the separation: push them apart again.
    for row in rows:
        for a, b in pairwise(row):
            x[b] = max(x[b], x[a] + SEPARATION)
    origin = min(x.values())
    return {s: v - origin for s, v in x.items()}


def _type1_conflicts(
    rows: Sequence[Sequence[Slot]], above: Mapping[Slot, list[Slot]]
) -> Conflicts:
    """Segments that cross an inner segment (between two dummies): long edges
    keep priority to run straight."""
    conflicts: Conflicts = set()
    for prev, layer in pairwise(rows):
        where = {s: i for i, s in enumerate(prev)}
        k0, scan = 0, 0
        for j, v in enumerate(layer):
            inner = (
                next((u for u in above[v] if isinstance(u, Dummy)), None)
                if isinstance(v, Dummy)
                else None
            )
            k1 = where[inner] if inner is not None else len(prev)
            if inner is not None or j == len(layer) - 1:
                for s in layer[scan : j + 1]:
                    for u in above[s]:
                        if (where[u] < k0 or k1 < where[u]) and not (
                            isinstance(u, Dummy) and isinstance(s, Dummy)
                        ):
                            conflicts.add(frozenset((u, s)))
                scan, k0 = j + 1, k1
    return conflicts


def _align(
    rows: Sequence[Sequence[Slot]],
    neighbours: Mapping[Slot, list[Slot]],
    conflicts: Conflicts,
) -> dict[Slot, Slot]:
    """Vertical alignment: every slot joins the block of a median neighbour
    in the row before when nothing stops it. Returns the root of each block."""
    pos = {s: i for row in rows for i, s in enumerate(row)}
    root: dict[Slot, Slot] = {s: s for row in rows for s in row}
    aligned: set[Slot] = set()
    for row in rows:
        last = -1
        for v in row:
            ws = sorted(neighbours[v], key=pos.__getitem__)
            if not ws:
                continue
            mid = (len(ws) - 1) / 2
            for i in range(math.floor(mid), math.ceil(mid) + 1):
                w = ws[i]
                if (
                    v not in aligned
                    and last < pos[w]
                    and frozenset((v, w)) not in conflicts
                ):
                    root[v] = root[w]
                    aligned.add(v)
                    last = pos[w]
    return root


def _compact(
    rows: Sequence[Sequence[Slot]], root: Mapping[Slot, Slot]
) -> dict[Slot, float]:
    """Horizontal compaction on the block graph: every block as far left as
    the separation allows, then right while that does not widen the
    drawing."""
    succ: dict[Slot, dict[Slot, float]] = {}
    pred: dict[Slot, dict[Slot, float]] = {}
    for row in rows:
        for u, v in pairwise(row):
            a, b = root[u], root[v]
            succ.setdefault(a, {})[b] = SEPARATION
            pred.setdefault(b, {})[a] = SEPARATION
    blocks = list(dict.fromkeys(root[s] for row in rows for s in row))
    topo = _topological(blocks, succ)
    xs: dict[Slot, float] = {}
    for b in topo:
        xs[b] = max((xs[a] + w for a, w in pred.get(b, {}).items()), default=0.0)
    for b in reversed(topo):
        after = [xs[c] - w for c, w in succ.get(b, {}).items()]
        if after:
            xs[b] = max(xs[b], min(after))
    return {s: xs[root[s]] for row in rows for s in row}


def _topological(
    blocks: Sequence[Slot], succ: Mapping[Slot, Mapping[Slot, float]]
) -> list[Slot]:
    waiting = dict.fromkeys(blocks, 0)
    for b in blocks:
        for c in succ.get(b, {}):
            waiting[c] += 1
    ready = [b for b in blocks if waiting[b] == 0]
    out: list[Slot] = []
    while ready:
        b = ready.pop()
        out.append(b)
        for c in succ.get(b, {}):
            waiting[c] -= 1
            if waiting[c] == 0:
                ready.append(c)
    if len(out) != len(blocks):  # pragma: no cover - the alignment prevents it
        raise ValueError("the block graph has a cycle")
    return out


def _pack(
    sizes: Sequence[tuple[float, float]],
    x_gap: float,
    y_gap: float,
    aspect: float | None,
) -> list[tuple[float, float]]:
    """Top left corner of every part: in rows, left to right, with the row
    width that brings the drawing closest to ``aspect`` (one row if None)."""
    if not sizes:
        return []
    total = sum(w for w, _ in sizes) + x_gap * (len(sizes) - 1)
    if aspect is None or len(sizes) == 1:
        return _shelves(sizes, total, x_gap, y_gap)[0]
    widest = max(w for w, _ in sizes)
    best: tuple[tuple[float, float, int], list[tuple[float, float]]] | None = None
    seen: set[float] = set()
    for k in range(1, len(sizes) + 1):
        limit = max(widest, total / k)
        if limit in seen:
            continue
        seen.add(limit)
        corners, width, height, n_rows = _shelves(sizes, limit, x_gap, y_gap)
        ratio = (width + x_gap) / (height + y_gap)
        score = (abs(math.log(ratio / aspect)), width * height, n_rows)
        if best is None or score < best[0]:
            best = (score, corners)
    assert best is not None
    return best[1]


def _shelves(
    sizes: Sequence[tuple[float, float]], limit: float, x_gap: float, y_gap: float
) -> tuple[list[tuple[float, float]], float, float, int]:
    """Parts left to right, a new row when the next one passes ``limit``:
    their corners, the width and height of the whole and the rows used."""
    corners: list[tuple[float, float]] = []
    x = y = row_height = width = 0.0
    rows = 1
    for w, h in sizes:
        if x > 0 and x + w > limit + 1e-9:
            x, y, rows = 0.0, y + row_height + y_gap, rows + 1
            row_height = 0.0
        corners.append((x, y))
        width = max(width, x + w)
        row_height = max(row_height, h)
        x += w + x_gap
    return corners, width, y + row_height, rows
