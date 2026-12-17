"""BIP-329 labels: import origin tags and export the genome summary.

Convention:

- The origin class of a deposit is a word ``tgc:CLASS`` or
  ``tgc:CLASS:provider`` anywhere in the label of its ``output`` record, or of
  its ``tx`` record for every own output of that transaction. The output
  record wins. Tags only count on roots (receive outputs), with one
  exception: on a received payjoin, a tag on its ``tx`` record or on any
  own output names the founder of the incoming sats.
  Different tags among them leave it unlabelled. And on a
  payment (a sent transaction that pays someone else), a tag on its ``tx``
  record declares the class of the recipient (``payee_founder``);
  undeclared, the recipient is UNK.
- A trail cut is declared with
  ``tgc:cut:ID`` or ``tgc:cut:ID:KIND`` on the ``output`` record of each
  coin sent to it, and ``tgc:return:ID`` on the ``output`` record of each
  deposit that came back, or on the ``addr`` record of a return address:
  every deposit to that address is a return. A return gets no founder from
  its tags; it takes what the cut passes on (``graph``).
- One founder per deposit transaction and tag: id ``txid``, or ``txid:vout``
  when outputs of the same transaction carry different tags.
- Every record is kept as it came, unknown types and fields included; a
  repeated ``type`` and ``ref`` keeps the last one.
- The export appends ``[tgc gG AN cjR]`` to the label of each unspent own
  output and strips it again on import.

The ``vout`` of an output is ``Output.vout`` when known (synced wallets),
or else its position in the transaction (wallet files, where the transaction
ids also stand in for real txids).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from thegreycow.core import (
    CUT_ID,
    ORIGIN_CLASSES,
    REVELATION_NAME,
    AnonsetEngine,
    Cut,
    CutKind,
    Founder,
    FounderClass,
    Output,
    Profile,
    Tx,
    TxType,
    Wallet,
    cut_problems,
    genome,
    payee_founder,
    payjoin_root,
)

MAX_LABEL = 255
"""Suggested maximum label length in BIP-329."""

TAG_PREFIX = "tgc:"
CUT_TAG = "tgc:cut:"
RETURN_TAG = "tgc:return:"
REV_TAG = "tgc:rev:"
"""``tgc:rev:NAME``
on an ``addr`` (that address, used or not), ``output`` (that coin) or
``tx`` record (every own output of it) reveals it in revelation NAME."""
_KINDS = {k.value: k for k in CutKind}
_SUMMARY = re.compile(r"\s*\[tgc [^\[\]]*\]\s*$")
_CLASSES = {c.value.lower(): c for c in ORIGIN_CLASSES}
"""A revelation is not an origin: ``tgc:REV`` is an unknown class."""

Record = dict[str, Any]


class LabelFileError(ValueError):
    """The JSONL file is not valid BIP-329."""


class WarningKind(StrEnum):
    DUPLICATE = "duplicate"
    UNKNOWN_CLASS = "unknown_class"
    CONFLICTING_TAGS = "conflicting_tags"
    TAG_NOT_ON_ROOT = "tag_not_on_root"
    WALLET_FILE_WINS = "wallet_file_wins"
    UNKNOWN_REF = "unknown_ref"
    TOO_LONG = "too_long"
    BAD_CUT = "bad_cut"
    BAD_REV = "bad_rev"


@dataclass(frozen=True)
class LabelWarning:
    kind: WarningKind
    ref: str
    detail: str = ""

    def __str__(self) -> str:
        tail = f": {self.detail}" if self.detail else ""
        return f"{self.kind.value} {self.ref}{tail}"


@dataclass(frozen=True)
class LabelFile:
    records: tuple[Record, ...]
    warnings: tuple[LabelWarning, ...] = ()

    def find(self, rtype: str, ref: str) -> Record | None:
        for r in self.records:
            if r["type"] == rtype and r["ref"] == ref:
                return r
        return None


@dataclass(frozen=True)
class Tag:
    cls: FounderClass
    provider: str | None = None


@dataclass(frozen=True)
class Applied:
    wallet: Wallet
    assigned: Mapping[str, str]
    """Coin id -> founder id taken from the labels."""
    warnings: tuple[LabelWarning, ...] = field(default_factory=tuple)


# Reading and writing JSONL


def parse_jsonl(text: str) -> LabelFile:
    records: list[Record] = []
    index: dict[tuple[str, str], int] = {}
    warnings: list[LabelWarning] = []
    for lineno, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LabelFileError(f"line {lineno}: not valid JSON ({exc.msg})") from None
        if not isinstance(record, dict):
            raise LabelFileError(f"line {lineno}: a record must be a JSON object")
        for field_name in ("type", "ref"):
            if not isinstance(record.get(field_name), str) or not record[field_name]:
                raise LabelFileError(f"line {lineno}: missing or empty {field_name}")
        if "label" in record and not isinstance(record["label"], str):
            raise LabelFileError(f"line {lineno}: label must be a string")
        key = (record["type"], record["ref"])
        if key in index:
            warnings.append(
                LabelWarning(WarningKind.DUPLICATE, record["ref"], f"line {lineno}")
            )
            records[index[key]] = record
        else:
            index[key] = len(records)
            records.append(record)
    return LabelFile(records=tuple(records), warnings=tuple(warnings))


def load_labels(path: str | Path) -> LabelFile:
    with open(path, encoding="utf-8") as fh:
        return parse_jsonl(fh.read())


def dumps(records: Iterable[Mapping[str, Any]]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)


# Tags


def strip_summary(label: str) -> str:
    return _SUMMARY.sub("", label)


def read_tag(label: str, ref: str) -> tuple[Tag | None, list[LabelWarning]]:
    """The origin tag of a label, if it has exactly one valid tag."""
    warnings: list[LabelWarning] = []
    tags: set[Tag] = set()
    for word in strip_summary(label).split():
        low = word.lower()
        if not low.startswith(TAG_PREFIX) or _is_cut_word(word) or _is_rev_word(low):
            continue
        parts = word.split(":", 2)
        cls = _CLASSES.get(parts[1].lower()) if len(parts) > 1 else None
        if cls is None:
            warnings.append(LabelWarning(WarningKind.UNKNOWN_CLASS, ref, word))
            continue
        provider = parts[2] if len(parts) > 2 and parts[2] else None
        tags.add(Tag(cls, provider))
    if len(tags) > 1:
        detail = ", ".join(sorted(_tag_text(t) for t in tags))
        warnings.append(LabelWarning(WarningKind.CONFLICTING_TAGS, ref, detail))
        return None, warnings
    return (next(iter(tags)) if tags else None), warnings


def _is_rev_word(low: str) -> bool:
    return low.startswith(REV_TAG)


def read_rev_tags(label: str, ref: str) -> tuple[list[str], list[LabelWarning]]:
    """The revelations a label puts its address, coin or transaction in,
    with warnings for malformed words."""
    names: list[str] = []
    warnings: list[LabelWarning] = []
    for word in strip_summary(label).split():
        low = word.lower()
        if not _is_rev_word(low):
            continue
        name = low.removeprefix(REV_TAG)
        if not REVELATION_NAME.match(name):
            warnings.append(LabelWarning(WarningKind.BAD_REV, ref, word))
        elif name not in names:
            names.append(name)
    return names, warnings


def rev_word(name: str) -> str:
    """The label word of revelation ``name``."""
    return f"{REV_TAG}{name}"


def _is_cut_word(word: str) -> bool:
    low = word.lower()
    return low.startswith(CUT_TAG) or low.startswith(RETURN_TAG)


def read_cut_tags(
    label: str, ref: str
) -> tuple[
    list[tuple[str, CutKind | None]],
    list[tuple[str, CutKind | None]],
    list[LabelWarning],
]:
    """The cuts a label sends its coin to (id and kind) and the cuts it is a
    return of, with warnings for malformed words."""
    sent: list[tuple[str, CutKind | None]] = []
    back: list[tuple[str, CutKind | None]] = []
    warnings: list[LabelWarning] = []
    for word in strip_summary(label).split():
        if not _is_cut_word(word):
            continue
        low = word.lower()
        parts = low.split(":")
        cid = parts[2] if len(parts) > 2 else ""
        kind: CutKind | None = None
        if len(parts) == 4:
            kind = _KINDS.get(parts[3])
            if kind is None:
                warnings.append(LabelWarning(WarningKind.BAD_CUT, ref, word))
                continue
        elif len(parts) != 3:
            warnings.append(LabelWarning(WarningKind.BAD_CUT, ref, word))
            continue
        if not CUT_ID.match(cid):
            warnings.append(LabelWarning(WarningKind.BAD_CUT, ref, word))
            continue
        if low.startswith(CUT_TAG):
            sent.append((cid, kind))
        else:
            back.append((cid, kind))
    return sent, back, warnings


def _tag_text(tag: Tag) -> str:
    return f"{TAG_PREFIX}{tag.cls.value}" + (f":{tag.provider}" if tag.provider else "")


def output_ref(tx_id: str, vout: int) -> str:
    return f"{tx_id}:{vout}"


def vout_of(out: Output, position: int) -> int:
    return out.vout if out.vout is not None else position


def label_texts(wallet: Wallet, labels: LabelFile | None) -> dict[str, str]:
    """The user's own words of each tx and output label, by the model's id
    (for the class suggestions), without TheGreyCow's tags and summary."""
    if labels is None:
        return {}
    texts: dict[str, str] = {}
    for tx in wallet.transactions:
        pairs = [("tx", tx.id, tx.id)]
        pairs += [
            ("output", output_ref(tx.id, vout_of(out, i)), out.id)
            for i, out in enumerate(tx.outputs)
        ]
        for rtype, ref, model_id in pairs:
            record = labels.find(rtype, ref)
            if record is None:
                continue
            words = [
                w
                for w in strip_summary(str(record.get("label", ""))).split()
                if not w.lower().startswith(TAG_PREFIX)
            ]
            if words:
                texts[model_id] = " ".join(words)
    return texts


def apply_labels(wallet: Wallet, labels: LabelFile) -> Applied:
    """Assign founders to the unlabelled deposits that carry a tag."""
    warnings: list[LabelWarning] = list(labels.warnings)
    refs = {
        output_ref(tx.id, vout_of(out, i))
        for tx in wallet.transactions
        for i, out in enumerate(tx.outputs)
    }
    refs |= {tx.id for tx in wallet.transactions}

    def tag_of(rtype: str, ref: str) -> Tag | None:
        record = labels.find(rtype, ref)
        if record is None or not record.get("label"):
            return None
        tag, found = read_tag(record["label"], ref)
        warnings.extend(found)
        return tag

    for r in labels.records:
        unknown = r["type"] in ("tx", "output") and r["ref"] not in refs
        tagged = read_tag(r.get("label", ""), r["ref"])[0] is not None
        if unknown and (tagged or read_rev_tags(r.get("label", ""), r["ref"])[0]):
            warnings.append(LabelWarning(WarningKind.UNKNOWN_REF, r["ref"]))

    cut_list, returns = _read_cuts(wallet, labels, warnings)
    revealed = _read_revealed(wallet, labels, warnings)
    founders = dict(wallet.founders)
    assigned: dict[str, str] = {}
    transactions = []
    for tx in wallet.transactions:
        tx_tag = tag_of("tx", tx.id)
        if tx.incoming is not None:
            transactions.append(
                _label_payjoin(tx, tx_tag, tag_of, founders, assigned, warnings)
            )
            continue
        if tx_tag is not None and _is_payment(tx):
            fid = payee_founder(tx.id)
            founders[fid] = Founder(
                id=fid, cls=tx_tag.cls, provider=tx_tag.provider, note="payee"
            )
            tx_tag = None  # names the recipient, not the change
        per_output: dict[int, Tag] = {}
        for pos, out in enumerate(tx.outputs):
            ref = output_ref(tx.id, vout_of(out, pos))
            tag = tag_of("output", ref)
            if tx.type is not TxType.RECEIVE:
                if tag is not None or (tx_tag is not None and out.own):
                    warnings.append(LabelWarning(WarningKind.TAG_NOT_ON_ROOT, ref))
                continue
            tag = tag or tx_tag
            if tag is None:
                continue
            if out.id in returns:
                warnings.append(
                    LabelWarning(WarningKind.BAD_CUT, ref, "a return has no class")
                )
                continue
            if out.founder is not None:
                f = founders[out.founder]
                if (f.cls, f.provider) != (tag.cls, tag.provider):
                    warnings.append(
                        LabelWarning(WarningKind.WALLET_FILE_WINS, ref, _tag_text(tag))
                    )
                continue
            per_output[pos] = tag
        if not per_output:
            transactions.append(tx)
            continue
        distinct = set(per_output.values())
        ids: dict[Tag, str] = {}
        outputs: list[Output] = list(tx.outputs)
        for pos, tag in per_output.items():
            if tag not in ids:
                vout = vout_of(outputs[pos], pos)
                base = tx.id if len(distinct) == 1 else output_ref(tx.id, vout)
                fid = _unique_id(base, founders)
                founders[fid] = Founder(id=fid, cls=tag.cls, provider=tag.provider)
                ids[tag] = fid
            outputs[pos] = replace(outputs[pos], founder=ids[tag])
            assigned[outputs[pos].id] = ids[tag]
        transactions.append(replace(tx, outputs=tuple(outputs)))

    new_wallet = replace(
        wallet,
        founders=founders,
        transactions=tuple(transactions),
        cuts=cut_list,
        revealed=revealed,
    )
    return Applied(wallet=new_wallet, assigned=assigned, warnings=tuple(warnings))


def _read_revealed(
    wallet: Wallet, labels: LabelFile, warnings: list[LabelWarning]
) -> dict[str, frozenset[str]]:
    """The wallet's revelations plus those its labels declare: the own coins
    of each, from ``addr``, ``output`` and ``tx`` records."""
    found: dict[str, set[str]] = {n: set(c) for n, c in wallet.revealed.items()}
    by_address: dict[str, list[str]] = {}
    by_ref: dict[str, str] = {}
    by_tx: dict[str, list[str]] = {}
    for tx in wallet.transactions:
        for pos, out in enumerate(tx.outputs):
            if not out.own:
                continue
            by_ref[output_ref(tx.id, vout_of(out, pos))] = out.id
            by_tx.setdefault(tx.id, []).append(out.id)
            if out.address is not None:
                by_address.setdefault(out.address, []).append(out.id)
    for r in labels.records:
        if r["type"] not in ("addr", "output", "tx") or not r.get("label"):
            continue
        names, bad = read_rev_tags(r["label"], r["ref"])
        warnings.extend(bad)
        if not names:
            continue
        if r["type"] == "addr":
            # An address not used yet reveals whatever comes to it later.
            coins = by_address.get(r["ref"], [])
        elif r["type"] == "output":
            coins = [by_ref[r["ref"]]] if r["ref"] in by_ref else []
        else:
            coins = by_tx.get(r["ref"], [])
        for name in names:
            found.setdefault(name, set()).update(coins)
    return {n: frozenset(c) for n, c in found.items()}


def _read_cuts(
    wallet: Wallet, labels: LabelFile, warnings: list[LabelWarning]
) -> tuple[tuple[Cut, ...], frozenset[str]]:
    """The wallet's cuts plus those its labels declare, and the ids of every
    return. A coin that would make the cuts inconsistent is left out with a
    warning."""
    order: list[str] = []
    kinds: dict[str, CutKind] = {}
    sent: dict[str, list[str]] = {}
    back: dict[str, list[str]] = {}
    addresses: dict[str, list[str]] = {}
    for cut in wallet.cuts:
        order.append(cut.id)
        kinds[cut.id] = cut.kind
        sent[cut.id] = list(cut.sent)
        back[cut.id] = list(cut.returns)
        addresses[cut.id] = list(cut.addresses)
    # A coin is sent to one cut and is a return of one cut at most; the two
    # can differ (a return cut again).
    taken_sent = {c for cut in wallet.cuts for c in cut.sent}
    taken_back = {c for cut in wallet.cuts for c in cut.returns}

    def ensure(cid: str) -> None:
        if cid not in sent:
            order.append(cid)
            sent[cid], back[cid], addresses[cid] = [], [], []

    for r in labels.records:
        if r["type"] != "addr" or not r.get("label"):
            continue
        s_tags, b_tags, found = read_cut_tags(r["label"], r["ref"])
        warnings.extend(found)
        if s_tags:
            warnings.append(LabelWarning(WarningKind.BAD_CUT, r["ref"], "tgc:cut"))
        for cid, kind in b_tags:
            ensure(cid)
            if kind is not None:
                kinds.setdefault(cid, kind)
            if r["ref"] not in addresses[cid]:
                addresses[cid].append(r["ref"])
    by_address = {a: cid for cid in order for a in addresses[cid]}
    for tx in wallet.transactions:
        for pos, out in enumerate(tx.outputs):
            if not out.own:
                continue
            ref = output_ref(tx.id, vout_of(out, pos))
            record = labels.find("output", ref)
            s_tags, b_tags = [], []
            if record is not None and record.get("label"):
                s_tags, b_tags, found = read_cut_tags(record["label"], ref)
                warnings.extend(found)
            if not b_tags and tx.type is TxType.RECEIVE and out.address in by_address:
                b_tags = [(by_address[out.address], None)]
            if len(s_tags) > 1 or len(b_tags) > 1:
                warnings.append(
                    LabelWarning(WarningKind.BAD_CUT, ref, "two roundtrips")
                )
                continue
            for tags, target, taken in (
                (s_tags, sent, taken_sent),
                (b_tags, back, taken_back),
            ):
                if not tags or out.id in taken:
                    continue
                cid, kind = tags[0]
                ensure(cid)
                if kind is not None:
                    kinds.setdefault(cid, kind)
                target[cid].append(out.id)
                taken.add(out.id)
    cuts = [
        Cut(
            cid,
            kinds.get(cid, CutKind.OTHER),
            tuple(sent[cid]),
            tuple(back[cid]),
            tuple(addresses[cid]),
        )
        for cid in order
    ]
    # Drop what makes them inconsistent, one coin at a time.
    while errors := cut_problems(replace(wallet, cuts=tuple(cuts))):
        bad = _culprit(errors[0], cuts)
        if bad is None:
            break
        warnings.append(LabelWarning(WarningKind.BAD_CUT, bad, errors[0]))
        cuts = [
            replace(
                c,
                sent=tuple(x for x in c.sent if x != bad),
                returns=tuple(x for x in c.returns if x != bad),
            )
            for c in cuts
        ]
    returns = frozenset(c for cut in cuts for c in cut.returns)
    return tuple(cuts), returns


def _culprit(error: str, cuts: Iterable[Cut]) -> str | None:
    """The coin an error of ``cut_problems`` is about (the last one named)."""
    coins = {c for cut in cuts for c in (*cut.sent, *cut.returns)}
    named = [w.strip(",.") for w in error.split() if w.strip(",.") in coins]
    return named[-1] if named else None


def _is_payment(tx: Tx) -> bool:
    """A sent transaction with an output to someone else."""
    if tx.type not in (TxType.NORMAL, TxType.PAYJOIN) or tx.incoming is not None:
        return False
    return any(not o.own for o in tx.outputs)


def _label_payjoin(
    tx: Tx,
    tx_tag: Tag | None,
    tag_of: Any,
    founders: dict[str, Founder],
    assigned: dict[str, str],
    warnings: list[LabelWarning],
) -> Tx:
    """The founder of the sats a received payjoin brought in, from the tag of
    its ``tx`` record or of any own output (Sparrow cannot name the virtual
    root). Different tags leave it unlabelled with a warning."""
    assert tx.incoming is not None
    tags: dict[Tag, str] = {}
    if tx_tag is not None:
        tags[tx_tag] = tx.id
    for pos, out in enumerate(tx.outputs):
        ref = output_ref(tx.id, vout_of(out, pos))
        tag = tag_of("output", ref)
        if tag is not None and out.own:
            tags.setdefault(tag, ref)
    if not tags:
        return tx
    if len(tags) > 1:
        detail = ", ".join(sorted(_tag_text(t) for t in tags))
        warnings.append(LabelWarning(WarningKind.CONFLICTING_TAGS, tx.id, detail))
        return tx
    tag = next(iter(tags))
    if tx.incoming.founder is not None:
        f = founders[tx.incoming.founder]
        if (f.cls, f.provider) != (tag.cls, tag.provider):
            warnings.append(
                LabelWarning(WarningKind.WALLET_FILE_WINS, tx.id, _tag_text(tag))
            )
        return tx
    fid = _unique_id(tx.id, founders)
    founders[fid] = Founder(id=fid, cls=tag.cls, provider=tag.provider)
    assigned[payjoin_root(tx.id)] = fid
    return replace(tx, incoming=replace(tx.incoming, founder=fid))


def _unique_id(base: str, taken: Mapping[str, Founder]) -> str:
    fid, n = base, 1
    while fid in taken:
        n += 1
        fid = f"{base}#{n}"
    return fid


# Export


def summary(engine: AnonsetEngine, coin: str) -> str:
    """``[tgc gG AN cjR]``: group, worst-observer anonset, blind hops."""
    gen = genome(engine.graph.wallet, coin, engine.profile, engine=engine)
    group = "?" if gen.group is None else str(int(gen.group))
    anonset = math.floor(min(gen.anonset.values()) + 0.5)
    return f"[tgc g{group} A{anonset} cj{gen.blind_hops}]"


def export_records(
    wallet: Wallet,
    labels: LabelFile | None,
    profile: Profile,
    *,
    with_summary: bool = True,
) -> tuple[list[Record], list[LabelWarning]]:
    """Records to write back: every imported record, plus the summaries."""
    records = [dict(r) for r in (labels.records if labels else ())]
    warnings: list[LabelWarning] = []
    if not with_summary:
        return records, warnings
    engine = AnonsetEngine.for_wallet(wallet, profile)
    unspent = set(wallet.unspent())
    position = {(r["type"], r["ref"]): i for i, r in enumerate(records)}
    for tx in wallet.transactions:
        for pos, out in enumerate(tx.outputs):
            if out.id not in unspent:
                continue
            ref = output_ref(tx.id, vout_of(out, pos))
            text = summary(engine, out.id)
            i = position.get(("output", ref))
            base = strip_summary(records[i].get("label", "")) if i is not None else ""
            label = f"{base} {text}" if base else text
            if len(label) > MAX_LABEL:
                warnings.append(LabelWarning(WarningKind.TOO_LONG, ref))
                if i is not None and "label" in records[i]:
                    records[i]["label"] = base
                continue
            if i is None:
                records.append({"type": "output", "ref": ref, "label": label})
            else:
                records[i]["label"] = label
    return records, warnings
