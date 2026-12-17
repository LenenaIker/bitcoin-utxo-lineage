"""BIP-329 import and export."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from thegreycow.bip329 import (
    MAX_LABEL,
    LabelFile,
    LabelFileError,
    Tag,
    WarningKind,
    apply_labels,
    dumps,
    export_records,
    label_texts,
    parse_jsonl,
    read_tag,
    strip_summary,
)
from thegreycow.core.model.domain import FounderClass, Group
from thegreycow.core.privacy.params import STANDARD
from thegreycow.wallet_file import WalletFileError, load, parse

FIXTURES = Path(__file__).parent.parent / "fixtures"
SPARROW = FIXTURES / "sparrow-labels.jsonl"
WALLET = FIXTURES / "labelled-wallet.yaml"


def objects(text: str) -> list[object]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def kinds(warnings: object) -> list[WarningKind]:
    return [w.kind for w in warnings]  # type: ignore[attr-defined]


# Reading


def test_parse_keeps_every_record_in_order() -> None:
    labels = parse_jsonl(SPARROW.read_text(encoding="utf-8"))
    assert [r["type"] for r in labels.records] == [
        "xpub", "tx", "output", "output", "addr", "output", "output", "silentpayment",
    ]  # fmt: skip
    assert labels.records[-1]["extra"] == {"a": [1, 2]}
    assert labels.warnings == ()


def test_duplicate_keeps_the_last_record_in_place() -> None:
    text = "\n".join(
        [
            '{"type": "output", "ref": "a:0", "label": "old"}',
            '{"type": "tx", "ref": "a", "label": "tx"}',
            '{"type": "output", "ref": "a:0", "label": "new"}',
        ]
    )
    labels = parse_jsonl(text)
    assert [r.get("label") for r in labels.records] == ["new", "tx"]
    assert kinds(labels.warnings) == [WarningKind.DUPLICATE]


@pytest.mark.parametrize(
    ("line", "error"),
    [
        ("{not json", "line 2: not valid JSON"),
        ("[1, 2]", "line 2: a record must be a JSON object"),
        ('{"type": "tx"}', "line 2: missing or empty ref"),
        ('{"type": "", "ref": "a"}', "line 2: missing or empty type"),
        ('{"type": "tx", "ref": "a", "label": 3}', "line 2: label must be a string"),
    ],
)
def test_invalid_lines_report_their_number(line: str, error: str) -> None:
    with pytest.raises(LabelFileError, match=error):
        parse_jsonl('{"type": "tx", "ref": "b"}\n' + line)


def test_blank_lines_are_skipped() -> None:
    assert len(parse_jsonl('\n{"type": "tx", "ref": "a"}\n\n').records) == 1


# Tags


@pytest.mark.parametrize(
    ("label", "tag"),
    [
        ("tgc:KYC:Kraken", Tag(FounderClass.KYC, "Kraken")),
        ("Withdrawal TGC:kyc:Kraken april", Tag(FounderClass.KYC, "Kraken")),
        ("tgc:F2F-anon", Tag(FounderClass.F2F_ANON)),
        ("tgc:p2p-trace:Bisq", Tag(FounderClass.P2P_TRACE, "Bisq")),
        ("Kraken withdrawal", None),
        ("tgc:KYC:Kraken tgc:KYC:Kraken", Tag(FounderClass.KYC, "Kraken")),
        ("tgc:KYC:Kraken [tgc g2 A35 cj2]", Tag(FounderClass.KYC, "Kraken")),
    ],
)
def test_read_tag(label: str, tag: Tag | None) -> None:
    found, warnings = read_tag(label, "r")
    assert found == tag
    assert warnings == []


def test_unknown_class_is_ignored_with_a_warning() -> None:
    found, warnings = read_tag("tgc:BANK:Foo tgc:UNK", "r")
    assert found == Tag(FounderClass.UNK)
    assert kinds(warnings) == [WarningKind.UNKNOWN_CLASS]


def test_two_different_tags_leave_the_coin_unlabelled() -> None:
    found, warnings = read_tag("tgc:KYC:Kraken tgc:F2F-anon", "r")
    assert found is None
    assert kinds(warnings) == [WarningKind.CONFLICTING_TAGS]


def test_strip_summary_only_removes_a_trailing_summary() -> None:
    assert strip_summary("Rent [tgc g2 A35 cj2]") == "Rent"
    assert strip_summary("[tgc g? A1 cj0]") == ""
    assert strip_summary("[tgc g2 A35 cj2] Rent") == "[tgc g2 A35 cj2] Rent"


# Applying tags to the wallet


def test_wallet_file_loads_its_labels() -> None:
    wf = load(WALLET)
    w = wf.wallet
    outs = w.outputs()
    # The tx tag covers both outputs of d1: one founder for the withdrawal.
    assert outs["u1"][1].founder == outs["u2"][1].founder == "d1"
    assert w.founders["d1"].cls is FounderClass.KYC
    assert w.founders["d1"].provider == "Kraken"
    assert outs["v1"][1].founder == "d2"
    assert w.founders["d2"].cls is FounderClass.P2P_TRACE
    assert outs["w1"][1].founder is None  # no tag: R0
    assert kinds(wf.label_warnings) == [WarningKind.TAG_NOT_ON_ROOT]
    assert wf.label_warnings[0].ref == "cj1:0"
    assert wf.labels is not None and len(wf.labels.records) == 8


def test_output_tag_wins_and_splits_founders() -> None:
    wf = parse(
        {
            "transactions": [
                {
                    "id": "d1",
                    "type": "receive",
                    "outputs": [
                        {"id": "u1", "amount": 1000},
                        {"id": "u2", "amount": 1000},
                    ],
                }
            ]
        }
    )
    labels = parse_jsonl(
        '{"type": "tx", "ref": "d1", "label": "tgc:KYC:Kraken"}\n'
        '{"type": "output", "ref": "d1:1", "label": "tgc:ID:Bitstamp"}\n'
    )
    applied = apply_labels(wf.wallet, labels)
    assert applied.assigned == {"u1": "d1:0", "u2": "d1:1"}
    assert applied.wallet.founders["d1:1"].provider == "Bitstamp"


def test_wallet_file_founder_wins_over_a_different_tag() -> None:
    wf = parse(
        {
            "founders": [{"id": "K1", "class": "KYC", "provider": "Kraken"}],
            "transactions": [
                {
                    "id": "d1",
                    "type": "receive",
                    "outputs": [{"id": "u1", "amount": 1000, "founder": "K1"}],
                }
            ],
        }
    )
    same = parse_jsonl('{"type": "tx", "ref": "d1", "label": "tgc:KYC:Kraken"}')
    assert apply_labels(wf.wallet, same).warnings == ()
    other = parse_jsonl('{"type": "tx", "ref": "d1", "label": "tgc:F2F-anon"}')
    applied = apply_labels(wf.wallet, other)
    assert applied.assigned == {}
    assert kinds(applied.warnings) == [WarningKind.WALLET_FILE_WINS]


def test_generated_founder_id_never_clashes() -> None:
    wf = parse(
        {
            "founders": [{"id": "d1", "class": "UNK"}],
            "transactions": [
                {"id": "d0", "type": "receive", "outputs": [
                    {"id": "x", "amount": 1000, "founder": "d1"}]},
                {"id": "d1", "type": "receive", "outputs": [
                    {"id": "u1", "amount": 1000}]},
            ],
        }
    )  # fmt: skip
    labels = parse_jsonl('{"type": "tx", "ref": "d1", "label": "tgc:MIN"}')
    applied = apply_labels(wf.wallet, labels)
    assert applied.assigned == {"u1": "d1#2"}
    assert applied.wallet.founders["d1"].cls is FounderClass.UNK


def test_tag_on_an_unknown_ref_is_reported() -> None:
    wf = load(WALLET)
    labels = parse_jsonl('{"type": "output", "ref": "zz:0", "label": "tgc:MIN"}')
    assert kinds(apply_labels(wf.wallet, labels).warnings) == [WarningKind.UNKNOWN_REF]


def test_unreadable_labels_are_a_wallet_file_error(tmp_path: Path) -> None:
    (tmp_path / "bad.jsonl").write_text("{oops\n", encoding="utf-8")
    data = {"labels": "bad.jsonl", "transactions": []}
    with pytest.raises(WalletFileError, match="line 1"):
        parse(data, base_dir=tmp_path)
    with pytest.raises(WalletFileError, match="cannot read"):
        parse({"labels": "missing.jsonl"}, base_dir=tmp_path)


# Export


def test_round_trip_without_summary_is_lossless() -> None:
    wf = load(WALLET)
    records, warnings = export_records(
        wf.wallet, wf.labels, STANDARD, with_summary=False
    )
    assert warnings == []
    assert objects(dumps(records)) == objects(SPARROW.read_text(encoding="utf-8"))


def test_export_appends_summaries_to_unspent_outputs() -> None:
    wf = load(WALLET)
    records, _ = export_records(wf.wallet, wf.labels, STANDARD)
    by_ref = {(r["type"], r["ref"]): r for r in records}
    # d1:0 (u1) is spent in cj1: no summary and no new record.
    assert ("output", "d1:0") not in by_ref
    assert by_ref["output", "d1:1"]["label"] == "Rent money [tgc g2 A1 cj0]"
    assert by_ref["output", "d1:1"]["spendable"] is True
    assert by_ref["output", "d2:0"]["label"].endswith("[tgc g1 A1 cj0]")
    assert by_ref["output", "d3:0"]["label"] == "From a friend [tgc g? A1 cj0]"
    # m1: one round of k = 10, Standard: 1 + 9 * 0.7 = 7.3.
    assert by_ref["output", "cj1:0"]["label"] == "Mixed tgc:F2F-anon [tgc g2 A7 cj1]"
    # c1 had no record: a new one with just the summary, at the end.
    assert records[-1] == {"type": "output", "ref": "cj1:1", "label": "[tgc g2 A1 cj0]"}
    assert int(Group.IDENTIFIED) == 2


def test_reexport_does_not_accumulate_summaries(tmp_path: Path) -> None:
    wf = load(WALLET)
    first, _ = export_records(wf.wallet, wf.labels, STANDARD)
    again, _ = export_records(wf.wallet, parse_jsonl(dumps(first)), STANDARD)
    assert again == first
    # And the exported file still yields the same founders.
    out = tmp_path / "labels.jsonl"
    out.write_text(dumps(first), encoding="utf-8")
    (tmp_path / "w.yaml").write_text(
        WALLET.read_text(encoding="utf-8").replace(
            "sparrow-labels.jsonl", "labels.jsonl"
        ),
        encoding="utf-8",
    )
    assert load(tmp_path / "w.yaml").wallet == wf.wallet


def test_too_long_label_is_exported_without_summary() -> None:
    wf = load(WALLET)
    long_label = "x" * (MAX_LABEL - 5)
    labels = LabelFile(
        records=(
            {"type": "output", "ref": "d3:0", "label": long_label + " [tgc g? A1 cj0]"},
        )
    )
    records, warnings = export_records(wf.wallet, labels, STANDARD)
    assert records[0]["label"] == long_label
    assert kinds(warnings) == [WarningKind.TOO_LONG]


def test_export_without_labels_creates_records() -> None:
    wf = load(WALLET)
    records, _ = export_records(wf.wallet, None, STANDARD)
    assert [r["ref"] for r in records] == ["d1:1", "d2:0", "d3:0", "cj1:0", "cj1:1"]


def test_explicit_vout_is_the_reference() -> None:
    # A synced wallet keeps only some outputs: u1 is output 2 of d1.
    wf = parse(
        {
            "transactions": [
                {
                    "id": "d1",
                    "type": "receive",
                    "outputs": [{"id": "u1", "amount": 1000, "vout": 2}],
                }
            ]
        }
    )
    labels = parse_jsonl(
        '{"type": "output", "ref": "d1:0", "label": "tgc:KYC"}\n'
        '{"type": "output", "ref": "d1:2", "label": "tgc:F2F-anon"}\n'
    )
    applied = apply_labels(wf.wallet, labels)
    assert applied.assigned == {"u1": "d1"}
    assert applied.wallet.founders["d1"].cls is FounderClass.F2F_ANON
    assert kinds(applied.warnings) == [WarningKind.UNKNOWN_REF]
    records, _ = export_records(applied.wallet, labels, STANDARD)
    assert records[1]["label"].startswith("tgc:F2F-anon [tgc g0 ")


def test_label_texts_keep_only_the_users_words() -> None:
    """For the class suggestions: by the model's id, without tgc: tags or
    the genome summary, and nothing for an empty label or unknown refs."""
    from thegreycow.core.model.domain import Output, Tx, TxType, Wallet

    tx = Tx(
        "d1",
        TxType.RECEIVE,
        ("x:0",),
        (Output("m1", 5, True, vout=0), Output("m2", 6, True, vout=3)),
    )
    wallet = Wallet(founders={}, transactions=(tx,))
    labels = parse_jsonl(
        dumps(
            [
                {"type": "tx", "ref": "d1", "label": "retirada Kraken tgc:KYC"},
                {"type": "output", "ref": "d1:3", "label": "Bisq [tgc a=3]"},
                {"type": "output", "ref": "d1:0", "label": "tgc:ID"},
                {"type": "output", "ref": "zz:0", "label": "Coinbase"},
            ]
        )
    )
    assert label_texts(wallet, labels) == {"d1": "retirada Kraken", "m2": "Bisq"}
    assert label_texts(wallet, None) == {}


def test_a_tag_on_a_payment_declares_its_recipient() -> None:
    """The tag on the
    ``tx`` record of a payment is the class of whoever received it."""
    from thegreycow.core import AncestryGraph, payee_founder

    wf = parse(
        {
            "founders": [{"id": "F", "class": "F2F-anon"}],
            "transactions": [
                {
                    "id": "d",
                    "type": "receive",
                    "outputs": [{"id": "c", "amount": 100_000, "founder": "F"}],
                },
                {
                    "id": "p",
                    "type": "normal",
                    "inputs": ["c"],
                    "outputs": [
                        {"id": "shop", "amount": 40_000, "own": False},
                        {"id": "ch", "amount": 59_000},
                    ],
                },
            ],
        }
    )
    # Undeclared, the recipient is a task: the change waits for it (R0).
    assert payee_founder("p") in AncestryGraph(wf.wallet).unlabelled_roots("ch")
    labels = parse_jsonl(
        json.dumps({"type": "tx", "ref": "p", "label": "tienda tgc:KYC:Amazon"})
    )
    applied = apply_labels(wf.wallet, labels)
    declared = applied.wallet.founder(payee_founder("p"))
    assert (declared.cls, declared.provider) == (FounderClass.KYC, "Amazon")
    assert payee_founder("p") in AncestryGraph(applied.wallet).founders("ch")
    assert not applied.warnings
