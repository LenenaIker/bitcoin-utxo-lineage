"""Payjoins: virtual root, labels, files."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from thegreycow.bip329 import WarningKind, apply_labels, parse_jsonl
from thegreycow.core.model.domain import (
    FounderClass,
    Group,
    Incoming,
    TxType,
    Wallet,
    payee_founder,
)
from thegreycow.core.model.genome import genome, payjoin_merge
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.anonset import AnonsetEngine, Observer
from thegreycow.core.privacy.params import STANDARD
from thegreycow.datadir import deposits, unlabelled
from thegreycow.store import Store
from thegreycow.wallet_file import WalletFileError, dump_data, parse


def wallet_data(incoming: dict[str, Any] | None = None) -> dict[str, Any]:
    pj: dict[str, Any] = {
        "id": "pj",
        "type": "payjoin",
        "inputs": ["d1c"],
        "outputs": [{"id": "pj:0", "amount": 1_499_000}],
    }
    if incoming is not None:
        pj["incoming"] = incoming
    return {
        "founders": [
            {"id": "F1", "class": "F2F-anon"},
            {"id": "B1", "class": "KYC", "provider": "BullBitcoin"},
        ],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [{"id": "d1c", "amount": 1_000_000, "founder": "F1"}],
            },
            pj,
        ],
    }


def received(founder: str | None = None) -> Wallet:
    incoming: dict[str, Any] = {"amount": 499_000}
    if founder is not None:
        incoming["founder"] = founder
    return parse(wallet_data(incoming)).wallet


def test_virtual_root_is_a_deposit_that_is_never_unspent() -> None:
    wallet = received()
    g = AncestryGraph(wallet)
    assert g.is_virtual("pj:payjoin") and g.is_root("pj:payjoin")
    assert g.roots("pj:0") == {"d1c", "pj:payjoin"}
    assert g.unlabelled_roots("pj:0") == {"pj:payjoin"}
    assert g.same_cluster("d1c", "pj:payjoin")
    assert g.spent_by("pj:payjoin") is wallet.tx("pj")
    assert wallet.unspent() == ["pj:0"]
    assert not g.is_payment_change("pj:0")


def test_labelled_payment_raises_the_group() -> None:
    wallet = received("B1")
    gen = genome(wallet, "pj:0", STANDARD)
    assert gen.founders == {"F1", "B1"}
    assert gen.group is Group.IDENTIFIED
    assert payjoin_merge(wallet, "pj") == (Group.UNTRACED, Group.IDENTIFIED)


def test_same_group_payjoin_reports_no_merge() -> None:
    data = wallet_data({"amount": 499_000, "founder": "F2"})
    data["founders"].append({"id": "F2", "class": "F2F-anon"})
    assert payjoin_merge(parse(data).wallet, "pj") is None


def test_received_payjoin_anonset_is_one_and_wasabi_keeps_the_input() -> None:
    engine = AnonsetEngine(AncestryGraph(received("B1")), STANDARD)
    assert engine.anonsets("pj:0") == {Observer.CHAIN: 1.0, Observer.RECIPIENT: 1.0}
    assert engine.wasabi_anonset("pj:0") == 1.0


def test_wallet_file_round_trip_and_checks() -> None:
    wf = parse(wallet_data({"amount": 499_000, "founder": "B1"}))
    assert wf.wallet.tx("pj").incoming == Incoming(499_000, "B1")
    again = parse(dump_data(wf))
    assert again.wallet == wf.wallet


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"amount": 400_000}, "own outputs exceed own inputs plus incoming"),
        ({"amount": 0}, "incoming.amount must be a positive integer"),
        ({"amount": 499_000, "founder": "X"}, "unknown founder X"),
        ({"amount": 499_000, "extra": 1}, "unknown key extra"),
    ],
)
def test_wallet_file_rejects_bad_incoming(change: dict[str, Any], error: str) -> None:
    with pytest.raises(WalletFileError, match=error):
        parse(wallet_data(change))


def test_incoming_only_on_a_payjoin() -> None:
    data = wallet_data({"amount": 499_000})
    data["transactions"][1]["type"] = "normal"
    with pytest.raises(WalletFileError, match="incoming is only allowed on a payjoin"):
        parse(data)


def sent() -> Wallet:
    data = wallet_data()
    data["transactions"][1]["outputs"] = [
        {"id": "payee", "amount": 1_300_000, "own": False},
        {"id": "pj:1", "amount": 699_000},
    ]
    return parse(data).wallet


def test_sent_payjoin_outputs_may_exceed_own_inputs() -> None:
    wallet = sent()
    assert wallet.tx("pj").type is TxType.PAYJOIN
    assert AncestryGraph(wallet).is_payment_change("pj:1")


@pytest.mark.parametrize(
    "record",
    [
        '{"type": "tx", "ref": "pj", "label": "Bull tgc:KYC:BullBitcoin"}',
        '{"type": "output", "ref": "pj:0", "label": "tgc:KYC:BullBitcoin"}',
    ],
)
def test_tag_on_tx_or_own_output_names_the_payment(record: str) -> None:
    applied = apply_labels(received(), parse_jsonl(record + "\n"))
    incoming = applied.wallet.tx("pj").incoming
    assert incoming is not None and incoming.founder == "pj"
    founder = applied.wallet.founders["pj"]
    assert (founder.cls.value, founder.provider) == ("KYC", "BullBitcoin")
    assert applied.assigned == {"pj:payjoin": "pj"}
    assert applied.warnings == ()


def test_different_tags_leave_the_payment_unlabelled() -> None:
    text = (
        '{"type": "tx", "ref": "pj", "label": "tgc:KYC:BullBitcoin"}\n'
        '{"type": "output", "ref": "pj:0", "label": "tgc:F2F-anon"}\n'
    )
    applied = apply_labels(received(), parse_jsonl(text))
    assert applied.wallet.tx("pj").incoming == Incoming(499_000, None)
    assert [w.kind for w in applied.warnings] == [WarningKind.CONFLICTING_TAGS]


def test_wallet_file_founder_wins_over_the_tag() -> None:
    text = '{"type": "tx", "ref": "pj", "label": "tgc:F2F-anon"}\n'
    applied = apply_labels(received("B1"), parse_jsonl(text))
    assert applied.wallet.tx("pj").incoming == Incoming(499_000, "B1")
    assert [w.kind for w in applied.warnings] == [WarningKind.WALLET_FILE_WINS]


def test_tag_on_a_sent_payjoin_declares_its_recipient() -> None:
    """A sent payjoin pays someone: the tag on its ``tx`` record is the class
    of the recipient."""
    wallet = sent()
    text = '{"type": "tx", "ref": "pj", "label": "tgc:KYC"}\n'
    applied = apply_labels(wallet, parse_jsonl(text))
    assert applied.warnings == ()
    assert applied.wallet.founder(payee_founder("pj")).cls is FounderClass.KYC


def test_unlabelled_and_deposits_list_the_payment() -> None:
    wallet = received()
    assert unlabelled(wallet) == ["pj:payjoin"]
    assert {"pj", "pj:payjoin"} <= set(deposits(wallet))
    assert unlabelled(received("B1")) == []


def test_store_round_trip_and_migration_from_schema_1(tmp_path: Path) -> None:
    wallet = received("B1")
    with Store(tmp_path / "tgc.sqlite") as store:
        store.save_wallet(wallet)
    with Store(tmp_path / "tgc.sqlite") as store, store._db as db:
        db.execute("DROP TABLE payjoin")
        db.execute("UPDATE version SET schema = 1")
    with Store(tmp_path / "tgc.sqlite") as store:
        assert store.load_wallet().tx("pj").incoming is None
        store.save_wallet(wallet)
        assert store.load_wallet() == wallet
    with Store(tmp_path / "tgc.sqlite") as store:
        assert store._db.execute("SELECT schema FROM version").fetchone() == (3,)


def test_payment_sats_change_nothing_downstream() -> None:
    # A spend of the payjoin output inherits both founders, as any merge.
    wallet = received("B1")
    tx = replace(
        wallet.tx("pj"),
        id="sp",
        type=TxType.NORMAL,
        inputs=("pj:0",),
        incoming=None,
        outputs=(replace(wallet.tx("pj").outputs[0], id="sp:0", amount=1_000),),
    )
    wallet = replace(wallet, transactions=(*wallet.transactions, tx))
    assert AncestryGraph(wallet).founders("sp:0") == {"F1", "B1"}
