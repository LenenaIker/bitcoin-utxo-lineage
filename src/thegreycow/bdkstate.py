"""BDK's wallet state inside the encrypted store.

BDK hands its state over as ``ChangeSet`` objects through
``Persister.custom``. A ``ChangeSet`` has no serialization of its own, so
each part is written out as JSON here and rebuilt with
``ChangeSet.from_aggregate_with_locked_outpoints``: descriptors, network,
local chain, transactions, floating txouts, anchors, seen and evicted times,
revealed indexes and locked outpoints. Each persisted ``ChangeSet`` is a row;
on opening, the rows of a descriptor are merged and stored back as one.
"""

from __future__ import annotations

import json
from typing import Any

import bdkpython as bdk

from thegreycow.store import Store

_NETWORKS = {
    str(n): n
    for n in (
        bdk.Network.BITCOIN,
        bdk.Network.TESTNET,
        bdk.Network.TESTNET4,
        bdk.Network.SIGNET,
        bdk.Network.REGTEST,
    )
}


def dumps(changeset: bdk.ChangeSet) -> str:
    cs = changeset
    graph = cs.tx_graph_changeset()
    data: dict[str, Any] = {
        "descriptor": _text(cs.descriptor()),
        "change_descriptor": _text(cs.change_descriptor()),
        "network": _text(cs.network()),
        "local_chain": [
            [c.height, _text(c.hash)] for c in cs.localchain_changeset().changes
        ],
        "txs": [tx.serialize().hex() for tx in graph.txs],
        "txouts": [
            [
                str(op.outpoint().txid),
                op.outpoint().vout,
                out.value.to_sat(),
                out.script_pubkey.to_bytes().hex(),
            ]
            for op, out in graph.txouts.items()
        ],
        "anchors": [
            [
                str(a.txid),
                a.confirmation_block_time.block_id.height,
                str(a.confirmation_block_time.block_id.hash),
                a.confirmation_block_time.confirmation_time,
            ]
            for a in graph.anchors
        ],
        "last_seen": {str(t): v for t, v in graph.last_seen.items()},
        "first_seen": {str(t): v for t, v in graph.first_seen.items()},
        "last_evicted": {str(t): v for t, v in graph.last_evicted.items()},
        "last_revealed": {
            str(d): i for d, i in cs.indexer_changeset().last_revealed.items()
        },
        "locked": [
            [str(op.outpoint().txid), op.outpoint().vout, locked]
            for op, locked in cs.locked_outpoints_changeset().items()
        ],
    }
    return json.dumps(data, sort_keys=True)


def loads(text: str) -> bdk.ChangeSet:
    data = json.loads(text)
    network = None if data["network"] is None else _NETWORKS[data["network"]]
    kind = (
        bdk.NetworkKind.MAIN if network is bdk.Network.BITCOIN else bdk.NetworkKind.TEST
    )

    def descriptor(value: str | None) -> bdk.Descriptor | None:
        return None if value is None else bdk.Descriptor(value, kind)

    local = bdk.LocalChainChangeSet(
        changes=[
            bdk.ChainChange(
                height=h, hash=None if x is None else bdk.BlockHash.from_string(x)
            )
            for h, x in data["local_chain"]
        ]
    )
    graph = bdk.TxGraphChangeSet(
        txs=[bdk.Transaction(bytes.fromhex(t)) for t in data["txs"]],
        txouts={
            _outpoint(t, v): bdk.TxOut(
                value=bdk.Amount.from_sat(a),
                script_pubkey=bdk.Script(bytes.fromhex(s)),
            )
            for t, v, a, s in data["txouts"]
        },
        anchors=[
            bdk.Anchor(
                confirmation_block_time=bdk.ConfirmationBlockTime(
                    block_id=bdk.BlockId(height=h, hash=bdk.BlockHash.from_string(b)),
                    confirmation_time=when,
                ),
                txid=bdk.Txid.from_string(t),
            )
            for t, h, b, when in data["anchors"]
        ],
        last_seen=_times(data["last_seen"]),
        first_seen=_times(data["first_seen"]),
        last_evicted=_times(data["last_evicted"]),
    )
    indexer = bdk.IndexerChangeSet(
        last_revealed={
            bdk.DescriptorId.from_string(k): v for k, v in data["last_revealed"].items()
        }
    )
    return bdk.ChangeSet.from_aggregate_with_locked_outpoints(
        descriptor(data["descriptor"]),
        descriptor(data["change_descriptor"]),
        network,
        local,
        graph,
        indexer,
        {_outpoint(t, v): locked for t, v, locked in data["locked"]},
    )


class StorePersistence(bdk.Persistence):
    """The state of one descriptor in ``store``."""

    def __init__(self, store: Store, descriptor: str) -> None:
        self.store = store
        self.descriptor = descriptor

    def exists(self) -> bool:
        return bool(self.store.bdk_changesets(self.descriptor))

    def initialize(self) -> bdk.ChangeSet:
        rows = self.store.bdk_changesets(self.descriptor)
        total = bdk.ChangeSet()  # type: ignore[no-untyped-call]
        for row in rows:
            total = bdk.ChangeSet.from_merge(total, loads(row))
        if len(rows) > 1:
            self.store.set_bdk_changeset(self.descriptor, dumps(total))
        return total

    def persist(self, changeset: bdk.ChangeSet) -> None:
        self.store.add_bdk_changeset(self.descriptor, dumps(changeset))


def _text(value: object | None) -> str | None:
    return None if value is None else str(value)


def _outpoint(txid: str, vout: int) -> bdk.HashableOutPoint:
    outpoint = bdk.OutPoint(txid=bdk.Txid.from_string(txid), vout=vout)
    return bdk.HashableOutPoint(outpoint)


def _times(values: dict[str, int]) -> dict[bdk.Txid, int]:
    return {bdk.Txid.from_string(t): v for t, v in values.items()}
