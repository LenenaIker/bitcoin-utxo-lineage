"""Ancestry graph of the wallet's own coins (design v2, "Grafo de ascendencia").

Nodes are own outputs, spent or not. An edge goes from each own input of a
transaction to each own output it creates:

- **blind**: an equal-amount output of a coinjoin (an output whose amount is a
  denomination of the round). An observer can only attribute it to our input
  with low probability.
- **transparent**: everything else. That includes the change of a coinjoin,
  which is *toxic*: it stays linked to the round's inputs with certainty.

Other participants of a round are not modelled as nodes; the anonset engine
uses the round's ``k`` and ``foreign_inputs`` instead.

A received payjoin adds one **virtual root**, ``txid:payjoin``: the sats the
other party brought in, as a deposit with its own founder. It is a parent of
every own output of the payjoin (transparent edges) and shares their
cluster. It is not an output of the chain: it is never unspent and never
offered to spend.

The graph also keeps the *transparent clusters*: groups of coins an observer
already links together. Two coins are in the same cluster when they were spent
together in a normal transaction, share an address, or are joined by a
transparent edge. Inputs registered together in a coinjoin are **not** united
by that alone, because the common-input heuristic does not apply to coinjoins;
they end up united only if the round gives them a common toxic change.

A **trail cut** (``thegreycow.core.cuts.cuts``) changes its returns, which are deposits:
the return of a strong cut has no parents and *inherits* the founders (and
the unlabelled roots) of the coins sent; the return of a weak cut, or of one
not judged yet, gets transparent edges from the coins sent, as if they had
been sent to it directly, and joins their cluster. Neither is an unlabelled
deposit by itself.

A **revelation** (``Wallet.revealed``) covers the final transparent clusters
of the coins revealed directly: whoever ties one coin to its owner ties the
whole cluster, back and forth, and the chain is public, so later evidence
counts too. Its founder (``revelation_founder``) is not a root: like a
payment recipient, it enters the genome of every coin whose lineage touches
that set, and a strong cut does not pass it on.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from functools import cached_property

from thegreycow.core.cuts.cuts import CutQuality, statuses
from thegreycow.core.model.domain import (
    Output,
    Tx,
    TxType,
    Wallet,
    is_revelation_founder,
    payee_founder,
    payjoin_root,
    revelation_founder,
)


class EdgeKind(StrEnum):
    """An edge of the graph: blind (to an equal output of a coinjoin) or transparent."""

    TRANSPARENT = "transparent"
    BLIND = "blind"


@dataclass(frozen=True)
class Edge:
    parent: str
    child: str
    kind: EdgeKind
    tx: str


class AncestryGraph:
    """The ancestry graph of a wallet's own coins and their transparent clusters (see
    the module)."""

    def __init__(self, wallet: Wallet) -> None:
        self.wallet = wallet
        self._coins: dict[str, Output] = {}
        self._created_by: dict[str, Tx] = {}
        self._spent_by: dict[str, Tx] = {}
        parents: dict[str, list[Edge]] = defaultdict(list)
        children: dict[str, list[Edge]] = defaultdict(list)
        self._uf = _UnionFind()
        self._unions: list[tuple[int, str, str]] = []
        self._views: dict[int, _UnionFind] = {}
        self._tx_index: dict[str, int] = {}
        self._add_transactions(parents, children)
        self._add_cut_returns(parents, children)
        self._freeze(parents, children)

    def _add_transactions(
        self, parents: dict[str, list[Edge]], children: dict[str, list[Edge]]
    ) -> None:
        """The coins, the edges from inputs to own outputs, and the unions:
        transparent edges, common inputs, reused addresses and payjoin."""
        wallet = self.wallet
        by_address: dict[str, str] = {}
        self._virtual: set[str] = set()
        for index, tx in enumerate(wallet.transactions):
            self._tx_index[tx.id] = index
            for inp in tx.inputs:
                self._spent_by[inp] = tx
            parent_ids = tx.inputs
            if tx.incoming is not None:
                root = payjoin_root(tx.id)
                self._coins[root] = Output(
                    id=root,
                    amount=tx.incoming.amount,
                    own=True,
                    founder=tx.incoming.founder,
                )
                self._created_by[root] = Tx(
                    id=root,
                    type=TxType.RECEIVE,
                    inputs=(),
                    outputs=(self._coins[root],),
                    height=tx.height,
                )
                self._spent_by[root] = tx
                self._uf.add(root)
                self._virtual.add(root)
                parent_ids = (*tx.inputs, root)
            for out in tx.outputs:
                if not out.own:
                    continue
                self._coins[out.id] = out
                self._created_by[out.id] = tx
                self._uf.add(out.id)
                if out.address is not None:
                    if out.address in by_address:
                        self._union(index, out.id, by_address[out.address])
                    else:
                        by_address[out.address] = out.id
                kind = _edge_kind(tx, out)
                for inp in parent_ids:
                    edge = Edge(parent=inp, child=out.id, kind=kind, tx=tx.id)
                    parents[out.id].append(edge)
                    children[inp].append(edge)
                    if kind is EdgeKind.TRANSPARENT:
                        self._union(index, inp, out.id)
            if tx.type in (TxType.NORMAL, TxType.PAYJOIN):
                for inp in parent_ids[1:]:
                    self._union(index, parent_ids[0], inp)

    def _add_cut_returns(
        self, parents: dict[str, list[Edge]], children: dict[str, list[Edge]]
    ) -> None:
        """The returns of the cuts: a weak cut, or one not judged yet, adds
        transparent edges from what was sent; the return of a strong one has
        no parents and inherits the founders of what was sent (``_inherit``)."""
        wallet = self.wallet
        self._cut_returns: set[str] = set()
        self._cut_parents: dict[str, tuple[str, ...]] = {}
        self._inherit: dict[str, tuple[str, ...]] = {}
        for st in statuses(wallet).values():
            if st.quality in (CutQuality.NONE, CutQuality.ORPHAN):
                continue
            for back in st.returning:
                ret_index = self._tx_index[back.tx]
                sent = tuple(
                    o.coin
                    for o in st.outgoing
                    if o.coin in self._coins
                    and self._tx_index[self._created_by[o.coin].id] < ret_index
                )
                if not sent:
                    continue
                for coin in back.coins:
                    if coin not in self._coins:
                        continue
                    self._cut_returns.add(coin)
                    if not st.keeps_ancestry:
                        self._inherit[coin] = sent
                        continue
                    self._cut_parents[coin] = sent
                    for inp in sent:
                        edge = Edge(
                            inp, coin, EdgeKind.TRANSPARENT, self._created_by[coin].id
                        )
                        parents[coin].append(edge)
                        children[inp].append(edge)
                        self._union(ret_index, inp, coin)

    def _freeze(
        self, parents: dict[str, list[Edge]], children: dict[str, list[Edge]]
    ) -> None:
        """Freeze the edges into tuples and start the memos."""
        self._parents = {c: tuple(parents.get(c, ())) for c in self._coins}
        blind: dict[str, list[Edge]] = defaultdict(list)
        for edges in self._parents.values():
            for e in edges:
                if e.kind is EdgeKind.BLIND:
                    blind[e.tx].append(e)
        self._blind_edges = {
            tx: tuple(sorted(es, key=lambda e: (e.parent, e.child)))
            for tx, es in blind.items()
        }
        self._children = {c: tuple(children.get(c, ())) for c in self._coins}
        self._anc_memo: dict[str, frozenset[str]] = {}
        self._lca_memo: dict[tuple[str, str], frozenset[str]] = {}
        self._desc_memo: dict[str, frozenset[str]] = {}
        self._hops_memo: dict[str, int] = {}
        self._roots_memo: dict[str, frozenset[str]] = {}
        self._founders_memo: dict[str, frozenset[str]] = {}
        self._linked_founders_memo: dict[str, frozenset[str]] = {}
        self._own_payees_memo: dict[str, frozenset[str]] = {}
        self._payees_memo: dict[str, frozenset[str]] = {}
        self._unlabelled_memo: dict[str, frozenset[str]] = {}
        self._revelations_memo: dict[str, frozenset[str]] = {}

    # Basic lookups

    def coins(self) -> list[str]:
        return list(self._coins)

    def output(self, coin: str) -> Output:
        return self._coins[coin]

    def created_by(self, coin: str) -> Tx:
        return self._created_by[coin]

    def spent_by(self, coin: str) -> Tx | None:
        return self._spent_by.get(coin)

    def parents(self, coin: str) -> tuple[Edge, ...]:
        return self._parents[coin]

    def blind_edges(self, tx: str) -> tuple[Edge, ...]:
        """Blind edges of coinjoin ``tx``, sorted by parent and child."""
        return self._blind_edges.get(tx, ())

    def children(self, coin: str) -> tuple[Edge, ...]:
        return self._children[coin]

    def is_root(self, coin: str) -> bool:
        return self._created_by[coin].type is TxType.RECEIVE

    def is_virtual(self, coin: str) -> bool:
        """The virtual root of a received payjoin, not a coin of the chain."""
        return coin in self._virtual

    def is_cut_return(self, coin: str) -> bool:
        """A deposit that came back from a trail cut with something sent."""
        return coin in self._cut_returns

    def cut_parents(self, coin: str) -> tuple[str, ...]:
        """The coins sent to the weak (or not yet judged) cut ``coin`` came
        back from: its parents. Empty for any other coin."""
        return self._cut_parents.get(coin, ())

    def inherited_from(self, coin: str) -> tuple[str, ...]:
        """The coins sent to the strong cut ``coin`` came back from: it has
        their founders. Empty for any other coin."""
        return self._inherit.get(coin, ())

    def is_received_payjoin(self, coin: str) -> bool:
        """Own output of a payjoin that brought sats in from the other party."""
        return self._created_by[coin].incoming is not None

    def is_blind_output(self, coin: str) -> bool:
        """Equal-amount output of a coinjoin."""
        tx = self._created_by[coin]
        return _edge_kind(tx, self._coins[coin]) is EdgeKind.BLIND

    def is_toxic(self, coin: str) -> bool:
        """Change of a coinjoin: linked with certainty to the round's inputs."""
        tx = self._created_by[coin]
        return tx.type is TxType.COINJOIN and not self.is_blind_output(coin)

    def is_payment_change(self, coin: str) -> bool:
        """Own output of a normal transaction or a sent payjoin that also pays
        someone else.

        The recipient of that payment knows this coin is ours (A = 1 for it).
        """
        tx = self._created_by[coin]
        if tx.incoming is not None:  # the payer's change, not a payment
            return False
        return tx.type in (TxType.NORMAL, TxType.PAYJOIN) and any(
            not o.own for o in tx.outputs
        )

    def payment_change_behind(self, coin: str) -> str | None:
        """The payment change ``coin`` stands for: itself, or the payment
        change sent to the weak cut it came back from (a weak cut is as if
        the coins sent had come here directly). None for any other coin."""
        if self.is_payment_change(coin):
            return coin
        for sent in self._cut_parents.get(coin, ()):
            found = self.payment_change_behind(sent)
            if found is not None:
                return found
        return None

    def blind_behind(self, coin: str) -> str | None:
        """The coinjoin output ``coin`` stands for: itself, or one sent to the
        weak cut it came back from (as ``payment_change_behind``). None for
        any other coin."""
        if self.is_blind_output(coin):
            return coin
        for sent in self._cut_parents.get(coin, ()):
            found = self.blind_behind(sent)
            if found is not None:
                return found
        return None

    def used_addresses(self) -> frozenset[str]:
        """Addresses that already appear in the wallet's history, own or paid."""
        return self._used_addresses

    @cached_property
    def _used_addresses(self) -> frozenset[str]:
        return frozenset(
            o.address
            for tx in self.wallet.transactions
            for o in tx.outputs
            if o.address is not None
        )

    # Ancestry

    def ancestors(self, coin: str) -> frozenset[str]:
        """Strict ancestors of ``coin`` (own coins only)."""
        return self._ancestors(coin)

    def lineage(self, coin: str) -> frozenset[str]:
        """``coin`` and its ancestors."""
        return self._ancestors(coin) | {coin}

    def is_ancestor(self, ancestor: str, coin: str) -> bool:
        return ancestor in self._ancestors(coin)

    def descendants(self, coin: str) -> frozenset[str]:
        return self._descendants(coin)

    def roots(self, coin: str) -> frozenset[str]:
        """Receive outputs in the lineage: where the coin's sats came from."""
        if coin not in self._roots_memo:
            lineage = self.lineage(coin)
            self._roots_memo[coin] = frozenset(c for c in lineage if self.is_root(c))
        return self._roots_memo[coin]

    def founders(self, coin: str) -> frozenset[str]:
        """Labelled founders in the lineage, and the recipient of every
        payment whose change is in it (``payee_founder``): that recipient saw
        the change."""
        if coin not in self._founders_memo:
            labelled = set(self.linked_founders(coin))
            for c in self.roots(coin):
                for sent in self._inherit.get(c, ()):
                    # A strong cut breaks the link a revelation is about.
                    labelled |= {
                        f for f in self.founders(sent) if not is_revelation_founder(f)
                    }
            payees = self.payees(coin) & set(self.wallet.founders)
            self._founders_memo[coin] = frozenset(labelled | payees)
        return self._founders_memo[coin]

    def linked_founders(self, coin: str) -> frozenset[str]:
        """``founders`` without what a strong cut passed on: the founders the
        chain itself ties to ``coin``. Two founders that only meet through a
        strong cut are not linked for the chain (``cost``)."""
        if coin not in self._linked_founders_memo:
            labelled = {
                f
                for c in self.roots(coin)
                if c not in self._cut_returns
                and (f := self._coins[c].founder) is not None
            }
            found = labelled | (self._own_payees(coin) & set(self.wallet.founders))
            found |= self.revelations(coin)
            self._linked_founders_memo[coin] = frozenset(found)
        return self._linked_founders_memo[coin]

    def revealed_set(self, name: str) -> frozenset[str]:
        """The coins revelation ``name`` covers: the transparent clusters
        of the coins revealed directly. Empty for an unknown name."""
        return self._revealed_sets.get(name, frozenset())

    def revealed_coins(self) -> frozenset[str]:
        """The coins every revelation covers, together."""
        return self._all_revealed

    def revelations(self, coin: str) -> frozenset[str]:
        """Founders of the revelations whose set the lineage of ``coin``
        touches (``revelation_founder``)."""
        if coin not in self._revelations_memo:
            found: frozenset[str] = frozenset()
            if self._revealed_sets:
                lineage = self.lineage(coin)
                found = frozenset(
                    revelation_founder(name)
                    for name, covered in self._revealed_sets.items()
                    if not lineage.isdisjoint(covered)
                )
            self._revelations_memo[coin] = found
        return self._revelations_memo[coin]

    @cached_property
    def _revealed_sets(self) -> dict[str, frozenset[str]]:
        result: dict[str, frozenset[str]] = {}
        for name, coins in sorted(self.wallet.revealed.items()):
            roots = {self._uf.find(c) for c in coins if c in self._coins}
            covered = frozenset(c for c in self._coins if self._uf.find(c) in roots)
            if covered:
                result[name] = covered
        return result

    @cached_property
    def _all_revealed(self) -> frozenset[str]:
        return frozenset().union(*self._revealed_sets.values())

    def _own_payees(self, coin: str) -> frozenset[str]:
        """``payee_founder`` of every payment whose change is in the lineage
        itself, without what a strong cut passed on."""
        if coin not in self._own_payees_memo:
            self._own_payees_memo[coin] = frozenset(
                payee_founder(self._created_by[c].id)
                for c in self.lineage(coin)
                if not self.is_virtual(c) and self.is_payment_change(c)
            )
        return self._own_payees_memo[coin]

    def payees(self, coin: str) -> frozenset[str]:
        """``payee_founder`` of every payment whose change is in the lineage,
        or in what a strong cut passed on, declared or not."""
        if coin not in self._payees_memo:
            found = set(self._own_payees(coin))
            for c in self.roots(coin):
                for sent in self._inherit.get(c, ()):
                    found |= self.payees(sent)
            self._payees_memo[coin] = frozenset(found)
        return self._payees_memo[coin]

    def unlabelled_roots(self, coin: str) -> frozenset[str]:
        """Receive outputs in the lineage that the user has not labelled, and
        the recipients of payments not declared yet (R0)."""
        if coin not in self._unlabelled_memo:
            roots = {
                c
                for c in self.roots(coin)
                if self._coins[c].founder is None and c not in self._cut_returns
            }
            for c in self.roots(coin):
                for sent in self._inherit.get(c, ()):
                    roots |= self.unlabelled_roots(sent)
            pending = self.payees(coin) - set(self.wallet.founders)
            self._unlabelled_memo[coin] = frozenset(roots | pending)
        return self._unlabelled_memo[coin]

    def blind_hops(self, coin: str) -> int:
        """Rounds accumulated on the *least* mixed path from a root to ``coin``.

        Taking the minimum is the conservative choice: a coin that merges a
        mixed and an unmixed parent is only as mixed as the unmixed one.
        """
        return self._blind_hops(coin)

    def rounds(self, coin: str) -> frozenset[str]:
        """Coinjoins whose blind edges lie in the lineage of ``coin``."""
        lineage = self.lineage(coin)
        return frozenset(
            e.tx for c in lineage for e in self._parents[c] if e.kind is EdgeKind.BLIND
        )

    def common_ancestors(self, a: str, b: str) -> frozenset[str]:
        """Coins in the lineage of both ``a`` and ``b`` (each counts as its own)."""
        return self.lineage(a) & self.lineage(b)

    def lowest_common_ancestors(self, a: str, b: str) -> frozenset[str]:
        """Common ancestors none of whose descendants is also a common ancestor."""
        key = (a, b) if a <= b else (b, a)
        if key not in self._lca_memo:
            common = self.common_ancestors(a, b)
            self._lca_memo[key] = frozenset(
                c for c in common if not (self._descendants(c) & common)
            )
        return self._lca_memo[key]

    def blind_rounds_between(self, ancestor: str, coin: str) -> frozenset[str]:
        """Coinjoins with a blind edge on some path from ``ancestor`` to ``coin``."""
        if ancestor != coin and not self.is_ancestor(ancestor, coin):
            return frozenset()
        on_path = (self._descendants(ancestor) | {ancestor}) & self.lineage(coin)
        return frozenset(
            e.tx
            for c in on_path
            for e in self._parents[c]
            if e.kind is EdgeKind.BLIND and e.parent in on_path
        )

    def sisters(self, coins: Iterable[str]) -> dict[str, frozenset[str]]:
        """Rounds that produced two or more blind outputs among ``coins``."""
        by_round: dict[str, set[str]] = defaultdict(set)
        for coin in coins:
            if self.is_blind_output(coin):
                by_round[self._created_by[coin].id].add(coin)
        return {tx: frozenset(cs) for tx, cs in by_round.items() if len(cs) > 1}

    # Clusters

    def same_cluster(self, a: str, b: str, before: int | None = None) -> bool:
        """Whether an observer links ``a`` and ``b``.

        With ``before``, only the evidence of transactions with a lower index
        counts: what the observer knew before that transaction. Needed when
        evaluating a past merge, whose own co-spend must not count as prior
        knowledge.
        """
        uf = self._uf if before is None else self._view(before)
        return uf.find(a) == uf.find(b)

    def cluster_root(self, coin: str, before: int | None = None) -> str:
        """A name of ``coin``'s transparent cluster: two coins have the same
        one exactly when ``same_cluster`` says so."""
        uf = self._uf if before is None else self._view(before)
        return uf.find(coin)

    def tx_index(self, tx_id: str) -> int:
        """Position of a transaction in the wallet history."""
        return self._tx_index[tx_id]

    def cluster(self, coin: str) -> frozenset[str]:
        root = self._uf.find(coin)
        return frozenset(c for c in self._coins if self._uf.find(c) == root)

    def _union(self, index: int, a: str, b: str) -> None:
        self._uf.union(a, b)
        self._unions.append((index, a, b))

    def _view(self, before: int) -> _UnionFind:
        if before not in self._views:
            uf = _UnionFind()
            for coin in self._coins:
                uf.add(coin)
            for index, a, b in self._unions:
                if index < before:
                    uf.union(a, b)
            self._views[before] = uf
        return self._views[before]

    # Memoized recursions. The graph is immutable after __init__ and acyclic
    # because wallet files only spend earlier outputs.

    def _ancestors(self, coin: str) -> frozenset[str]:
        if coin not in self._anc_memo:
            result: set[str] = set()
            for e in self._parents[coin]:
                result.add(e.parent)
                result |= self._ancestors(e.parent)
            self._anc_memo[coin] = frozenset(result)
        return self._anc_memo[coin]

    def _descendants(self, coin: str) -> frozenset[str]:
        if coin not in self._desc_memo:
            result: set[str] = set()
            for e in self._children[coin]:
                result.add(e.child)
                result |= self._descendants(e.child)
            self._desc_memo[coin] = frozenset(result)
        return self._desc_memo[coin]

    def _blind_hops(self, coin: str) -> int:
        if coin not in self._hops_memo:
            edges = self._parents[coin]
            self._hops_memo[coin] = min(
                (
                    self._blind_hops(e.parent) + (e.kind is EdgeKind.BLIND)
                    for e in edges
                ),
                default=0,
            )
        return self._hops_memo[coin]


def _edge_kind(tx: Tx, out: Output) -> EdgeKind:
    if tx.round is not None and out.amount in tx.round.k:
        return EdgeKind.BLIND
    return EdgeKind.TRANSPARENT


class _UnionFind:
    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def add(self, x: str) -> None:
        self._parent.setdefault(x, x)

    def find(self, x: str) -> str:
        root = x
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[x] != root:
            self._parent[x], x = root, self._parent[x]
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self._parent[rb] = ra
