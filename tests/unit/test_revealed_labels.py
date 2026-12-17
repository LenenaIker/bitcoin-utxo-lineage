"""Revelations in the BIP-329 labels: ``tgc:rev:NAME`` on addr, output and
tx records."""

from __future__ import annotations

from typing import Any

from thegreycow.bip329 import (
    LabelFile,
    WarningKind,
    apply_labels,
    dumps,
    parse_jsonl,
    read_rev_tags,
    read_tag,
)
from thegreycow.core.model.domain import (
    Founder,
    FounderClass,
    Group,
    Output,
    Tx,
    TxType,
    Wallet,
)
from thegreycow.core.model.genome import genome
from thegreycow.core.privacy.params import STANDARD

LEAKED = "bc1qleakedaddress0000000000000000000000"


def wallet() -> Wallet:
    """Two cash deposits; u2 pays to LEAKED, consolidated later with u3."""
    founders = {
        "F1": Founder("F1", FounderClass.F2F_ANON, "Ana"),
        "F2": Founder("F2", FounderClass.F2F_ANON, "Bea"),
        "F3": Founder("F3", FounderClass.F2F_ANON, "Carla"),
    }
    txs = (
        Tx("d1", TxType.RECEIVE, (), (Output("u1", 200_000, True, "F1", "bc1qa"),)),
        Tx("d2", TxType.RECEIVE, (), (Output("u2", 150_000, True, "F2", LEAKED),)),
        Tx("d3", TxType.RECEIVE, (), (Output("u3", 120_000, True, "F3", "bc1qc"),)),
        Tx(
            "t1",
            TxType.NORMAL,
            ("u2", "u3"),
            (Output("c1", 260_000, True, None, "bc1qd", vout=1),),
        ),
    )
    return Wallet(founders=founders, transactions=txs)


def labels(*records: dict[str, Any]) -> LabelFile:
    return parse_jsonl(dumps(records))


def test_the_three_kinds_of_record() -> None:
    applied = apply_labels(
        wallet(),
        labels(
            {"type": "addr", "ref": LEAKED, "label": "tgc:rev:leak"},
            {"type": "output", "ref": "d1:0", "label": "mine tgc:rev:invoice"},
            {"type": "tx", "ref": "t1", "label": "tgc:rev:shown"},
        ),
    )
    assert applied.wallet.revealed == {
        "leak": frozenset({"u2"}),
        "invoice": frozenset({"u1"}),
        "shown": frozenset({"c1"}),
    }
    assert not applied.warnings


def test_a_revealed_address_reveals_its_cluster() -> None:
    w = apply_labels(
        wallet(), labels({"type": "addr", "ref": LEAKED, "label": "tgc:rev:leak"})
    ).wallet
    for coin in ("u2", "u3", "c1"):
        g = genome(w, coin, STANDARD)
        assert "rev:leak" in g.founders
        assert g.group is Group.IDENTIFIED
    assert "rev:leak" not in genome(w, "u1", STANDARD).founders


def test_e41_an_unused_address_reveals_what_comes_later() -> None:
    """E41: the label is on an own address that has not received yet."""
    w = wallet()
    early = Wallet(founders=w.founders, transactions=w.transactions[:1])
    leak = labels({"type": "addr", "ref": LEAKED, "label": "tgc:rev:leak"})
    before = apply_labels(early, leak).wallet
    assert before.revealed == {"leak": frozenset()}
    assert "rev:leak" not in genome(before, "u1", STANDARD).founders
    after = apply_labels(w, leak).wallet
    assert "rev:leak" in genome(after, "u2", STANDARD).founders


def test_bad_names_and_rev_as_a_class_warn() -> None:
    names, warnings = read_rev_tags("tgc:rev:Bad_Name tgc:rev:ok tgc:rev:ok", "r")
    assert names == ["ok"]
    assert [w.kind for w in warnings] == [WarningKind.BAD_REV]
    tag, warnings = read_tag("tgc:REV", "r")
    assert tag is None
    assert [w.kind for w in warnings] == [WarningKind.UNKNOWN_CLASS]
    # A revelation word is not an origin tag, and does not hide one.
    tag, warnings = read_tag("tgc:KYC:Kraken tgc:rev:leak", "r")
    assert tag is not None and tag.cls is FounderClass.KYC
    assert not warnings


def test_an_unknown_ref_warns() -> None:
    applied = apply_labels(
        wallet(), labels({"type": "output", "ref": "zz:0", "label": "tgc:rev:leak"})
    )
    assert WarningKind.UNKNOWN_REF in [w.kind for w in applied.warnings]
    assert applied.wallet.revealed == {"leak": frozenset()}
