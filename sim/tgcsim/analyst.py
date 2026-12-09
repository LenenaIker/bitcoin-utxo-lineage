"""A minimal analyst, independent of TheGreyCow's model.

It sees the transactions of the wallet as a chain analyst would and links
coins with three signals, nothing else:

1. **Common inputs**: every input of a transaction that is not a coinjoin
   belongs to one owner, together with its change.
2. **Coinjoin change**: the non-standard output of a round is linked to the
   wallet's inputs of that round (a generous analyst: in real rounds that
   link needs amount analysis and does not always succeed).
3. **Identity**: a deposit from an exchange with KYC, and a payment to one,
   tell the exchange who owns that cluster.

Equal outputs of a round are never linked to anything. Merges of coins of
different groups with only a probable link are measured apart, in
``metrics`` (``cross_group_link``), with Wasabi's score. The ground truth it
is scored against (which group each deposit belongs to) comes from the
simulation, not from TheGreyCow.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from tgcsim.behavior import Destination
from thegreycow.core import FounderClass, TxType, Wallet

GROUP_OF = {
    FounderClass.KYC: "KYC",
    FounderClass.P2P_TRACE: "P2P",
    FounderClass.F2F_ANON: "cash",
}


class _Union:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, items: list[str]) -> None:
        if not items:
            return
        first = self.find(items[0])
        for item in items[1:]:
            other = self.find(item)
            if other != first:
                self.parent[other] = first


@dataclass(frozen=True)
class Exposure:
    clusters: int
    """Clusters with at least one deposit."""
    cross_group_clusters: int
    """Clusters that hold deposits of two or more groups."""
    identified_deposits: dict[str, int]
    """Per group, deposits in a cluster the analyst can name."""
    deposits: dict[str, int]
    identified_unspent_sats: int
    """Unspent sats in named clusters, beyond the KYC deposits themselves."""


def analyse(wallet: Wallet, hidden_change: Collection[str] = ()) -> Exposure:
    """``hidden_change``: payments whose change the analyst did not find;
    their change is not linked to their inputs. Empty, it knows every change
    (the generous analyst: it links every change it finds)."""
    uf = _Union()
    identified: set[str] = set()
    deposit_group: dict[str, str] = {}
    for tx in wallet.transactions:
        own_out = [o.id for o in tx.outputs if o.own]
        for coin in own_out:
            uf.find(coin)
        if tx.type is TxType.RECEIVE:
            for out in tx.outputs:
                if out.own and out.founder is not None:
                    cls = wallet.founders[out.founder].cls
                    deposit_group[out.id] = GROUP_OF.get(cls, cls.value)
                    if cls is FounderClass.KYC:
                        identified.add(out.id)
            continue
        if tx.type is TxType.COINJOIN:
            assert tx.round is not None
            change = [o.id for o in tx.outputs if o.own and o.amount not in tx.round.k]
            if change:
                uf.union([*tx.inputs, *change])
            continue
        if tx.id in hidden_change:
            uf.union(list(tx.inputs))
        else:
            uf.union([*tx.inputs, *own_out])
        if any(o.address == Destination.KYC.value for o in tx.outputs if not o.own):
            identified.add(tx.inputs[0])

    named = {uf.find(c) for c in identified}
    groups_in: dict[str, set[str]] = {}
    for coin, group in deposit_group.items():
        groups_in.setdefault(uf.find(coin), set()).add(group)
    deposits: dict[str, int] = {}
    named_deposits: dict[str, int] = {}
    for coin, group in deposit_group.items():
        deposits[group] = deposits.get(group, 0) + 1
        if uf.find(coin) in named:
            named_deposits[group] = named_deposits.get(group, 0) + 1
    outputs = wallet.outputs()
    sats = sum(
        outputs[c][1].amount
        for c in wallet.unspent()
        if uf.find(c) in named and c not in identified
    )
    return Exposure(
        clusters=len(groups_in),
        cross_group_clusters=sum(1 for g in groups_in.values() if len(g) > 1),
        identified_deposits=named_deposits,
        deposits=deposits,
        identified_unspent_sats=sats,
    )
