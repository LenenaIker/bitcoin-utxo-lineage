"""Chain transactions to wallet: receive, normal, coinjoin candidates, rounds."""

from __future__ import annotations

import pytest

from thegreycow.core.model.detect import (
    ChainInput,
    ChainOutput,
    ChainTx,
    Converted,
    SyncWarningKind,
    convert,
    founders_of,
    looks_like_coinjoin,
    order,
    pending_ancestry,
)
from thegreycow.core.model.domain import Founder, FounderClass, Incoming, TxType
from thegreycow.core.model.genome import genome
from thegreycow.core.privacy.params import STANDARD
from thegreycow.wallet_file import validate

DEN = 5_000_000


def out(vout: int, amount: int, own: bool, address: str | None = None) -> ChainOutput:
    return ChainOutput(vout=vout, amount=amount, own=own, address=address)


def inp(ref: str) -> ChainInput:
    txid, vout = ref.split(":")
    return ChainInput(txid, int(vout))


def deposit(txid: str, *amounts: int, height: int = 100) -> ChainTx:
    """A deposit from outside: one foreign input, own outputs first."""
    outs = tuple(out(i, a, True) for i, a in enumerate(amounts))
    return ChainTx(
        txid, (inp(f"ext{txid}:0"),), (*outs, out(len(outs), 7, False)), height
    )


def wasabi_round(
    txid: str, own_in: list[str], height: int = 110, foreign: list[str] | None = None
) -> ChainTx:
    """Wasabi 2.x shape: 4 own and 6 foreign inputs, 8 outputs of DEN (3 own),
    two of 262144 (one own), our change and a foreign change."""
    foreign = foreign if foreign is not None else [f"f{i}:0" for i in range(6)]
    outputs = (
        *(out(i, DEN, i < 3) for i in range(8)),
        out(8, 262_144, True),
        out(9, 262_144, False),
        out(10, 123_456, True),
        out(11, 987_654, False),
    )
    return ChainTx(txid, tuple(inp(r) for r in [*own_in, *foreign]), outputs, height)


def test_receive_keeps_only_own_outputs() -> None:
    conv = convert([deposit("d1", 1000, 2000)])
    (tx,) = conv.wallet.transactions
    assert tx.type is TxType.RECEIVE
    assert [o.id for o in tx.outputs] == ["d1:0", "d1:1"]
    assert all(o.vout is not None for o in tx.outputs)
    assert conv.candidates == () and conv.warnings == ()


def test_payment_keeps_change_and_payment() -> None:
    pay = ChainTx(
        "p1",
        (inp("d1:0"), inp("d1:1")),
        (out(0, 1500, False, "bcrt1qpay"), out(1, 1400, True)),
        101,
    )
    conv = convert([deposit("d1", 1000, 2000), pay])
    tx = conv.wallet.transactions[1]
    assert tx.type is TxType.NORMAL
    assert tx.inputs == ("d1:0", "d1:1")
    assert [(o.id, o.own, o.address) for o in tx.outputs] == [
        ("p1:0", False, "bcrt1qpay"),
        ("p1:1", True, None),
    ]
    validate(conv.wallet)


def test_payment_with_many_outputs_is_not_a_coinjoin() -> None:
    # Equal amounts but every input is ours: a batch payment, not a round.
    batch = ChainTx(
        "b1",
        (inp("d1:0"),),
        (out(0, 300, False), out(1, 300, False), out(2, 300, True)),
        101,
    )
    conv = convert([deposit("d1", 1000), batch])
    assert conv.wallet.transactions[1].type is TxType.NORMAL
    assert conv.candidates == ()


def test_consolidation() -> None:
    cons = ChainTx("c1", (inp("d1:0"), inp("d2:0")), (out(0, 2900, True),), 102)
    conv = convert([deposit("d1", 1000), deposit("d2", 2000), cons])
    assert conv.wallet.transactions[2].type is TxType.NORMAL
    assert conv.wallet.transactions[2].inputs == ("d1:0", "d2:0")


def test_received_payjoin_has_a_virtual_root_to_label() -> None:
    # The payer adds two inputs; our output takes our input and the payment.
    pj = ChainTx(
        "pj",
        (inp("d1:0"), inp("x:0"), inp("y:0")),
        (out(0, 5000, True), out(1, 800, False)),
        101,
    )
    conv = convert([deposit("d1", 1000), pj])
    tx = conv.wallet.transactions[1]
    assert tx.type is TxType.PAYJOIN
    assert [o.id for o in tx.outputs] == ["pj:0"]
    assert tx.incoming == Incoming(4000, None)
    assert [(w.kind, w.amount) for w in conv.warnings] == [
        (SyncWarningKind.PAYJOIN_RECEIVED, 4000)
    ]
    validate(conv.wallet, check_amounts=False)


def test_received_payjoin_founder_carries_over() -> None:
    pj = ChainTx(
        "pj", (inp("d1:0"), inp("x:0")), (out(0, 5000, True), out(1, 800, False))
    )
    founders = {"K": Founder("K", FounderClass.KYC)}
    conv = convert(
        [deposit("d1", 1000), pj],
        founders=founders,
        labelled={"pj:payjoin": "K"},
    )
    assert conv.wallet.transactions[1].incoming == Incoming(4000, "K")
    assert conv.warnings == ()
    assert founders_of(conv.wallet) == {"pj:payjoin": "K"}


def test_sent_payjoin_keeps_the_payment() -> None:
    # We pay 900; the payee adds an input of 300 and takes 1200.
    pj = ChainTx(
        "sp",
        (inp("d1:0"), inp("x:0")),
        (out(0, 1200, False), out(1, 95, True)),
        101,
    )
    conv = convert([deposit("d1", 1000), pj])
    tx = conv.wallet.transactions[1]
    assert tx.type is TxType.PAYJOIN and tx.incoming is None
    assert [o.id for o in tx.outputs] == ["sp:0", "sp:1"]
    assert [w.kind for w in conv.warnings] == [SyncWarningKind.PAYJOIN_SENT]


def test_payjoin_batching_receiver_with_negative_balance_is_sent() -> None:
    # We receive 300 but also pay 500 to a third party in the same tx.
    pj = ChainTx(
        "pj",
        (inp("d1:0"), inp("x:0")),
        (out(0, 800, True), out(1, 500, False), out(2, 100, False)),
    )
    conv = convert([deposit("d1", 1000), pj])
    tx = conv.wallet.transactions[1]
    assert tx.type is TxType.PAYJOIN and tx.incoming is None


def test_wasabi_shape_is_a_pending_candidate() -> None:
    chain = [deposit("d1", 30_000_000), wasabi_round("cj1", ["d1:0"])]
    assert looks_like_coinjoin(chain[1], {"d1:0"})
    conv = convert(chain)
    tx = conv.wallet.transactions[1]
    assert conv.candidates == ("cj1",)
    assert tx.type is TxType.NORMAL and tx.round is None
    assert [w.kind for w in conv.warnings] == [SyncWarningKind.PENDING_COINJOIN]
    # Pessimistic until confirmed: only own outputs, all transparent.
    assert all(o.own for o in tx.outputs)


def test_confirmed_candidate_becomes_a_round() -> None:
    chain = [deposit("d1", 30_000_000), wasabi_round("cj1", ["d1:0"])]
    conv = convert(chain, confirmed={"cj1": "kruw"})
    tx = conv.wallet.transactions[1]
    assert tx.type is TxType.COINJOIN
    assert tx.round is not None
    assert tx.round.k == {262_144: 2, DEN: 8}
    assert tx.round.foreign_inputs == 6
    assert tx.round.coordinator == "kruw"
    assert len(tx.outputs) == 5  # 3 of DEN, one of 262144, the change
    validate(conv.wallet)
    gen = genome(conv.wallet, "cj1:0", STANDARD)
    assert gen.blind_hops == 1
    assert genome(conv.wallet, "cj1:10", STANDARD).toxic


def test_remix_counts_foreign_equal_outputs_of_an_earlier_round() -> None:
    first = wasabi_round("cj1", ["d1:0"])
    # The second round spends our cj1:0 and, as foreign inputs, two foreign
    # equal outputs of cj1, its foreign change and an unrelated coin.
    second = wasabi_round(
        "cj2",
        ["cj1:0"],
        height=120,
        foreign=["cj1:5", "cj1:6", "cj1:11", "z:0"],
    )
    conv = convert(
        [deposit("d1", 30_000_000), first, second],
        confirmed={"cj1": None, "cj2": None},
    )
    rnd = conv.wallet.transactions[2].round
    assert rnd is not None
    assert rnd.foreign_inputs == 4
    assert rnd.foreign_from == {"cj1": {DEN: 2}}
    validate(conv.wallet)


def test_round_after_an_unconfirmed_candidate_has_no_foreign_from() -> None:
    first = wasabi_round("cj1", ["d1:0"])
    second = wasabi_round("cj2", ["cj1:0"], height=120, foreign=["cj1:5", "z:0"])
    conv = convert([deposit("d1", 30_000_000), first, second], confirmed={"cj2": None})
    rnd = conv.wallet.transactions[2].round
    assert rnd is not None and rnd.foreign_from == {}


def test_order_puts_parents_first_and_unconfirmed_last() -> None:
    d1 = deposit("d1", 1000, height=100)
    child = ChainTx("zz", (inp("d1:0"),), (out(0, 900, True),), 100)
    mempool = ChainTx("aa", (inp("zz:0"),), (out(0, 800, True),), None, seen=5)
    assert [t.txid for t in order([mempool, child, d1])] == ["d1", "zz", "aa"]


def test_labels_carry_over_between_syncs() -> None:
    founders = {"F": Founder("F", FounderClass.KYC, "Kraken")}
    conv = convert([deposit("d1", 1000)], founders=founders, labelled={"d1:0": "F"})
    assert founders_of(conv.wallet) == {"d1:0": "F"}
    assert conv.wallet.transactions[0].outputs[0].founder == "F"


@pytest.mark.parametrize("foreign", [[], ["f0:0"]])
def test_too_few_foreign_inputs_is_not_a_candidate(foreign: list[str]) -> None:
    tx = wasabi_round("cj1", ["d1:0"], foreign=foreign)
    assert not looks_like_coinjoin(tx, {"d1:0"})


def test_rejected_candidate_is_a_payjoin_without_warning() -> None:
    chain = [deposit("d1", 30_000_000), wasabi_round("cj1", ["d1:0"])]
    conv = convert(chain, rejected={"cj1"})
    tx = conv.wallet.transactions[1]
    assert tx.type is TxType.PAYJOIN and tx.incoming is None
    assert len(tx.outputs) == 12  # foreign outputs kept, as payments
    assert conv.candidates == ("cj1",)
    assert conv.warnings == ()


def spend(txid: str, own_in: list[str], *amounts: int, height: int = 120) -> ChainTx:
    """A normal spend: own inputs, a payment and own change outputs."""
    outs = tuple(out(i + 1, a, True) for i, a in enumerate(amounts))
    return ChainTx(
        txid, tuple(inp(r) for r in own_in), (out(0, 9, False), *outs), height
    )


def pending_wallet() -> tuple[Converted, list[str]]:
    chain = [
        deposit("d1", 6_000_000, 6_000_000, 6_000_000, 6_000_000),
        deposit("d2", 1_000_000),
        wasabi_round("cj", ["d1:0", "d1:1", "d1:2", "d1:3"]),
        spend("pay", ["cj:0"], 4_000_000),
    ]
    conv = convert(chain)
    return conv, list(conv.candidates)


def test_pending_ancestry_finds_descendants_of_an_unconfirmed_candidate() -> None:
    conv, candidates = pending_wallet()
    assert candidates == ["cj"]
    found = pending_ancestry(conv.wallet, ["cj:1", "pay:1", "d2:0"], candidates)
    # Its own outputs and what descends from them; the other deposit does not.
    assert found == {"cj": ("cj:1", "pay:1")}


def test_pending_ancestry_is_empty_without_pending_candidates() -> None:
    conv, _ = pending_wallet()
    assert pending_ancestry(conv.wallet, ["cj:1", "pay:1"], []) == {}
    assert pending_ancestry(conv.wallet, ["d2:0"], ["cj"]) == {}
