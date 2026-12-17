"""The ancestry of one or more coins as a plain graph, ready for
``layout.layered``.

With several coins it is the union of their ancestries: an ancestor they
share (a deposit, a round, a payment) is one node with a branch to each,
and ``reaches`` says how many of them it leads to.

Nodes are the own coins of the lineage (spent or not), each with what a
drawing needs: amount, kind (deposit, mixed output, toxic change or other)
and, for deposits, the founder's name. Edges keep their kind (blind for a
coinjoin's equal output, transparent otherwise) and the transaction.

``drawing_graph`` puts the transactions in as nodes too (input -> tx ->
output): a coinjoin links every input to every output, and drawing those
m x n edges directly is unreadable, while through the round they are m + n.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from thegreycow.core.model.domain import TxType, Wallet
from thegreycow.core.model.graph import AncestryGraph, EdgeKind
from thegreycow.core.presentation.explain import founder_name


class NodeKind(StrEnum):
    """How a coin of the lineage is drawn."""

    DEPOSIT = "deposit"
    MIXED = "mixed"
    """An equal output of a coinjoin (reached by a blind edge)."""
    TOXIC = "toxic"
    """The change of a coinjoin: linked to the round's inputs."""
    OTHER = "other"
    """Change of a payment, output of a consolidation and the like."""


@dataclass(frozen=True)
class TreeNode:
    """A coin of the lineage, with what the drawing shows of it."""

    coin: str
    amount: int
    kind: NodeKind
    tx: str
    founder: str | None
    """Founder name of a deposit (None while it is unlabelled)."""
    founder_class: str | None
    spent: bool
    reaches: int = 1
    """How many of the tree's coins have this one in their lineage (itself
    included): two or more is an ancestor they share."""


@dataclass(frozen=True)
class TreeEdge:
    """An edge of the lineage: from a parent coin to a child, with its kind and
    transaction."""

    parent: str
    child: str
    kind: EdgeKind
    tx: str


@dataclass(frozen=True)
class TreeTx:
    """A transaction of the lineage that spends own coins (not a deposit)."""

    id: str
    type: TxType
    inputs: tuple[str, ...]
    """Its own inputs in the lineage."""
    outputs: tuple[str, ...]
    """Its own outputs in the lineage."""
    reaches: int = 1
    """How many of the tree's coins descend from one of its outputs: two or
    more is a transaction they share, such as a round both came out of."""


@dataclass(frozen=True)
class LineageTree:
    """Some coins and their ancestors, as a plain graph for drawing."""

    coins: tuple[str, ...]
    """The coins whose ancestry this is, in the order given."""
    nodes: tuple[TreeNode, ...]
    """In wallet order: parents before children."""
    edges: tuple[TreeEdge, ...]
    txs: tuple[TreeTx, ...] = ()
    """In wallet order."""


TX_PREFIX = "tx:"


def tx_key(txid: str) -> str:
    """Node id of a transaction in ``drawing_graph``."""
    return TX_PREFIX + txid


def drawing_graph(tree: LineageTree) -> tuple[list[str], list[tuple[str, str]]]:
    """Nodes and edges to lay out: coins and transactions, in wallet order."""
    coins = [n.coin for n in tree.nodes]
    keys = [tx_key(tx.id) for tx in tree.txs]
    if set(keys) & set(coins):
        raise ValueError("a coin id looks like a transaction key")
    created = {c: tx for tx in tree.txs for c in tx.outputs}
    nodes: list[str] = []
    for coin in coins:
        tx = created.get(coin)
        if tx is not None and tx_key(tx.id) not in nodes:
            nodes.append(tx_key(tx.id))
        nodes.append(coin)
    edges = [(c, tx_key(tx.id)) for tx in tree.txs for c in tx.inputs]
    edges += [(tx_key(tx.id), c) for tx in tree.txs for c in tx.outputs]
    return nodes, edges


def lineage_tree(
    wallet: Wallet,
    coins: str | Iterable[str],
    graph: AncestryGraph | None = None,
) -> LineageTree:
    """The lineage of ``coins`` (one coin, or several for the union of their
    lineages); ``graph`` reuses an ancestry graph of the same wallet."""
    targets = (coins,) if isinstance(coins, str) else tuple(dict.fromkeys(coins))
    if not targets:
        raise ValueError("a lineage tree needs at least one coin")
    g = AncestryGraph(wallet) if graph is None else graph
    lineages = [g.lineage(c) for c in targets]
    members = frozenset().union(*lineages)
    reaches = Counter(c for lineage in lineages for c in lineage)
    order = {c: i for i, c in enumerate(g.coins())}
    spent = wallet.spent_by()
    nodes = []
    for c in sorted(members, key=order.__getitem__):
        out = g.output(c)
        tx = g.created_by(c)
        founder = wallet.founders.get(out.founder) if out.founder else None
        nodes.append(
            TreeNode(
                coin=c,
                amount=out.amount,
                kind=_kind(g, c, tx.type),
                tx=tx.id,
                founder=founder_name(founder) if founder else None,
                founder_class=founder.cls.value if founder else None,
                spent=c in spent or g.is_virtual(c),
                reaches=reaches[c],
            )
        )
    edges = tuple(
        TreeEdge(e.parent, e.child, e.kind, e.tx)
        for n in nodes
        for e in g.parents(n.coin)
        if e.parent in members
    )
    txs: dict[str, tuple[list[str], list[str]]] = {}
    for e in edges:
        ins, outs = txs.setdefault(e.tx, ([], []))
        if e.parent not in ins:
            ins.append(e.parent)
        if e.child not in outs:
            outs.append(e.child)
    tx_order = {tx.id: i for i, tx in enumerate(wallet.transactions)}
    return LineageTree(
        coins=targets,
        nodes=tuple(nodes),
        edges=edges,
        txs=tuple(
            TreeTx(
                tid,
                wallet.tx(tid).type,
                tuple(ins),
                tuple(outs),
                reaches=sum(1 for lineage in lineages if lineage.intersection(outs)),
            )
            for tid, (ins, outs) in sorted(txs.items(), key=lambda i: tx_order[i[0]])
        ),
    )


def _kind(g: AncestryGraph, coin: str, tx_type: TxType) -> NodeKind:
    if tx_type is TxType.RECEIVE:
        return NodeKind.DEPOSIT
    if g.is_blind_output(coin):
        return NodeKind.MIXED
    if g.is_toxic(coin):
        return NodeKind.TOXIC
    return NodeKind.OTHER
