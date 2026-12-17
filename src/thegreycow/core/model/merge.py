"""Structure of a merge: which rounds a set of coins undoes when spent together.

Merging coins tells the
analyst they share an owner. Besides the floor ``min A / 2^(n - 1)``, three
rules can undo part of the coins' mixing:

- a) toxic change or pre-mix ancestor in S: that round counts as k = 1;
- b) two outputs of the same round: that round uses ``k_pair``;
- c) outputs of different rounds with a common ancestor: the blind hops below
  the lowest common ancestor are nullified (intersection).

This module finds, for every coin of S, the rounds that the merge *exposes*
and whether each one is nullified (a, c) or reduced to ``k_pair`` (b). It is
purely structural; ``AnonsetEngine.merged_anonset`` turns it into numbers.

Rules a and c are the same mechanism seen from two sides. For a pair (u, v),
the *anchors* of u are the coins in u's lineage that an observer already links
to v's lineage: a common ancestor, or a coin in the same transparent cluster
as one of v's lineage (a toxic change, a cluster mate as in E19). A round is
*exposed* for u when it has a blind edge x -> y in u's lineage such that x is
an anchor or descends from one, and y is not an anchor. If y were an anchor,
both coins would descend from the same blind output and the merge would not
reveal anything about that round.

A round exposed for both u and v is a sister round (rule b): both coins come
out of it through different blind outputs. Every other exposed round is
nullified. Nullified wins when two pairs disagree.
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import combinations

from thegreycow.core.model.graph import AncestryGraph, EdgeKind


class OverrideKind(StrEnum):
    NULLIFY = "nullify"
    """The round adds no gain: k = 1 (rules a and c)."""
    PAIR = "pair"
    """The round's gain counts the merged sisters as one output among
    ``k_pair`` candidates (rule b)."""


@dataclass(frozen=True)
class PairLink:
    """What merging coins u and v reveals."""

    u: str
    v: str
    anchors_u: frozenset[str]
    anchors_v: frozenset[str]
    sister_rounds: frozenset[str]
    nullified_u: frozenset[str]
    nullified_v: frozenset[str]

    @property
    def linked(self) -> bool:
        """True when the observer already links the two lineages."""
        return bool(self.anchors_u or self.anchors_v)


@dataclass(frozen=True)
class MergeStructure:
    coins: tuple[str, ...]
    overrides: Mapping[str, Mapping[str, OverrideKind]] = field(default_factory=dict)
    """Per coin: round txid -> override applied to that coin's lineage."""
    pairs: tuple[PairLink, ...] = ()

    def sister_rounds(self) -> frozenset[str]:
        return frozenset(r for p in self.pairs for r in p.sister_rounds)

    def nullified_rounds(self) -> frozenset[str]:
        return frozenset(r for p in self.pairs for r in p.nullified_u | p.nullified_v)


PairMemo = MutableMapping[tuple[str, str, int | None], "PairLink"]
"""Pair analyses already made on one graph, by ``(u, v, before)``."""


def analyze(
    graph: AncestryGraph,
    coins: Sequence[str],
    before: int | None = None,
    *,
    memo: PairMemo | None = None,
) -> MergeStructure:
    """Merge structure of ``coins``. ``before``: see ``AncestryGraph.same_cluster``.
    ``memo``: where the caller keeps the pair analyses of this graph
    (``AnonsetEngine`` does), so that they are made once."""
    if memo is None:
        memo = {}
    unique = tuple(dict.fromkeys(coins))
    overrides: dict[str, dict[str, OverrideKind]] = {c: {} for c in unique}
    pairs: list[PairLink] = []
    for u, v in combinations(unique, 2):
        link = _pair(graph, u, v, before, memo)
        pairs.append(link)
        for coin, nullified in ((u, link.nullified_u), (v, link.nullified_v)):
            for rnd in link.sister_rounds:
                overrides[coin].setdefault(rnd, OverrideKind.PAIR)
            for rnd in nullified:
                overrides[coin][rnd] = OverrideKind.NULLIFY
    return MergeStructure(
        coins=unique,
        overrides={c: o for c, o in overrides.items() if o},
        pairs=tuple(pairs),
    )


def _pair(
    graph: AncestryGraph, u: str, v: str, before: int | None, memo: PairMemo
) -> PairLink:
    key = (u, v, before)
    if key not in memo:
        memo[key] = _compute_pair(graph, u, v, before)
    return memo[key]


def _compute_pair(graph: AncestryGraph, u: str, v: str, before: int | None) -> PairLink:
    anchors_u = _anchors(graph, u, v, before)
    anchors_v = _anchors(graph, v, u, before)
    exposed_u = _exposed(graph, u, anchors_u)
    exposed_v = _exposed(graph, v, anchors_v)
    sisters = exposed_u & exposed_v
    return PairLink(
        u=u,
        v=v,
        anchors_u=anchors_u,
        anchors_v=anchors_v,
        sister_rounds=sisters,
        nullified_u=exposed_u - sisters,
        nullified_v=exposed_v - sisters,
    )


def _anchors(
    graph: AncestryGraph, u: str, v: str, before: int | None
) -> frozenset[str]:
    """Coins of u's lineage that the observer links to v's lineage."""
    other = graph.lineage(v)
    roots = {graph.cluster_root(d, before) for d in other}
    return frozenset(
        c
        for c in graph.lineage(u)
        if c in other or graph.cluster_root(c, before) in roots
    )


def _exposed(graph: AncestryGraph, u: str, anchors: frozenset[str]) -> frozenset[str]:
    if not anchors:
        return frozenset()
    reach = set(anchors)
    for a in anchors:
        reach |= graph.descendants(a)
    rounds: set[str] = set()
    for c in graph.lineage(u):
        for e in graph.parents(c):
            if (
                e.kind is EdgeKind.BLIND
                and e.parent in reach
                and e.child not in anchors
            ):
                rounds.add(e.tx)
    return frozenset(rounds)
