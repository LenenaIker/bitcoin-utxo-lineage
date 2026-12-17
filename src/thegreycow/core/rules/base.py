"""Shared types of the rule engine."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from thegreycow.core.model.domain import Group, Wallet
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.model.merge import MergeStructure
from thegreycow.core.privacy.anonset import AnonsetEngine
from thegreycow.core.privacy.params import Profile
from thegreycow.core.rules.findings import Finding, UndoesMix

__all__ = ["Context", "Finding"]


@dataclass(frozen=True)
class Context:
    wallet: Wallet
    graph: AncestryGraph
    engine: AnonsetEngine
    profile: Profile
    coins: tuple[str, ...]
    structure: MergeStructure
    height: int | None = None
    destination: str | None = None

    def groups(self) -> dict[Group, frozenset[str]]:
        """Labelled founders of the coins, by traceability group.

        Each coin counts as its most identified group, with all its founders:
        a coin that already joins groups (a past merge, or a received payjoin)
        joins nothing new when spent alone.
        """
        by_group: dict[Group, set[str]] = {}
        for coin in self.coins:
            founders = self.graph.founders(coin)
            if not founders:
                continue
            grp = max(self.engine.founder_group(f) for f in founders)
            by_group.setdefault(grp, set()).update(founders)
        return {g: frozenset(fs) for g, fs in by_group.items()}

    def is_post_mix(self, coin: str) -> bool:
        return bool(self.graph.rounds(coin))

    @cached_property
    def undone_mixes(self) -> tuple[UndoesMix, ...]:
        """Each nullified round of a pair whose input is in the same
        cluster as the other coin of the pair (R2; R8 leaves these out)."""
        links = []
        g = self.graph
        for link in self.structure.pairs:
            for u, v, rounds in (
                (link.u, link.v, link.nullified_u),
                (link.v, link.u, link.nullified_v),
            ):
                lineage = g.lineage(u)
                for rnd in sorted(rounds):
                    edges = [e for e in g.blind_edges(rnd) if e.child in lineage]
                    for e in edges:
                        if g.same_cluster(v, e.parent):
                            tx = self.wallet.tx(rnd)
                            assert tx.round is not None
                            links.append(
                                UndoesMix(
                                    mixed=u,
                                    linked=v,
                                    round=rnd,
                                    input=e.parent,
                                    k=tx.round.k[g.output(e.child).amount],
                                    toxic_change=g.is_toxic(v)
                                    and g.created_by(v).id == rnd,
                                )
                            )
                            break
        return tuple(links)
