"""Revealed coins on a data directory: what ``tgc reveal`` and the app do
(periphery: it reaches the core only through ``thegreycow.core``).

A revelation lives in the BIP-329 labels (``bip329``): ``tgc:rev:NAME`` on
an ``addr`` record (that address, used or not), an ``output`` record (that
coin) or a ``tx`` record (every own output of it). References that are not
of the wallet are counted and dropped, never stored: a leak may list
thousands of other people's addresses.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import bdkpython as bdk

from thegreycow.bip329 import LabelFile, output_ref, read_rev_tags, rev_word, vout_of
from thegreycow.core import REVELATION_NAME, AncestryGraph, Wallet
from thegreycow.datadir import DataDirError
from thegreycow.store import Store
from thegreycow.sync import ChainSource

_TXID = re.compile(r"^[0-9a-fA-F]{64}$")
_OUTPOINT = re.compile(r"^([0-9a-fA-F]{64}):(\d{1,6})$")


@dataclass(frozen=True)
class RevealCount:
    """What ``reveal`` did with the references it was given."""

    added: int
    """References of the wallet marked now."""
    already: int
    """References of the wallet that already were in this revelation."""
    foreign: int
    """Well-formed references that are not of the wallet: not kept."""
    malformed: int
    """Rows without an address, txid:vout or txid."""


@dataclass(frozen=True)
class Revelation:
    """One revelation of a wallet, for listing it."""

    name: str
    refs: int
    """Label records that carry it."""
    coins: int
    """Own coins it covers, spent or not (the transparent clusters)."""
    unspent: int


def rows(text: str) -> list[list[str]]:
    """The cells of each non-empty row: a CSV (comma, semicolon or tab) or
    plain text with one reference per line."""
    found: list[list[str]] = []
    sample = text[:4096]
    delimiter = next((d for d in ",;\t" if d in sample), None)
    lines = text.splitlines()
    if delimiter is None:
        return [[line.strip()] for line in lines if line.strip()]
    for row in csv.reader(io.StringIO(text), delimiter=delimiter):
        cells = [c.strip() for c in row if c.strip()]
        if cells:
            found.append(cells)
    return found


def check_name(name: str) -> None:
    if not REVELATION_NAME.match(name):
        raise DataDirError("cli_reveal_bad_name", name=name)


def reveal(
    store: Store,
    source: ChainSource | None,
    name: str,
    table: Iterable[Sequence[str]],
    *,
    apply: bool = True,
) -> RevealCount:
    """Put the references of ``table`` (rows of cells; the first cell of
    each row that is an address, a ``txid:vout`` or a ``txid``) in
    revelation ``name``. Without ``source`` an address counts only when it
    already appears in the wallet's history. With ``apply`` False nothing is
    written: the count is what it would do (the app shows it first)."""
    check_name(name)
    wallet = store.load_wallet()
    own_refs, own_txs, own_addresses = _own(wallet)
    targets: list[tuple[str, str]] = []
    foreign = malformed = 0
    for row in table:
        found = _first_ref(row, source)
        if found is None:
            malformed += 1
            continue
        rtype, ref = found
        if rtype == "output":
            mine = ref in own_refs
        elif rtype == "tx":
            mine = ref in own_txs
        else:
            mine = ref in own_addresses or _is_mine(source, ref)
        if not mine:
            foreign += 1
            continue
        if (rtype, ref) not in targets:
            targets.append((rtype, ref))
    if not targets and not malformed and not foreign:
        raise DataDirError("cli_reveal_nothing")
    labels = store.labels()
    records = [dict(r) for r in (labels.records if labels else ())]
    index = {(r["type"], r["ref"]): i for i, r in enumerate(records)}
    word = rev_word(name)
    added = already = 0
    for rtype, ref in targets:
        i = index.get((rtype, ref))
        if i is None:
            index[(rtype, ref)] = len(records)
            records.append({"type": rtype, "ref": ref, "label": word})
            added += 1
            continue
        label = str(records[i].get("label", ""))
        if name in read_rev_tags(label, ref)[0]:
            already += 1
            continue
        records[i]["label"] = f"{label} {word}".strip()
        added += 1
    if added and apply:
        store.set_labels(LabelFile(records=tuple(records)))
    return RevealCount(added, already, foreign, malformed)


def drop(store: Store, name: str) -> int:
    """Remove revelation ``name`` from every label; how many records had it."""
    check_name(name)
    labels = store.labels()
    records = [dict(r) for r in (labels.records if labels else ())]
    count = 0
    for r in records:
        label = str(r.get("label", ""))
        if name not in read_rev_tags(label, r["ref"])[0]:
            continue
        words = [w for w in label.split() if w.lower() != rev_word(name)]
        r["label"] = " ".join(words)
        count += 1
    if not count:
        raise DataDirError("cli_reveal_unknown", name=name)
    store.set_labels(LabelFile(records=tuple(records)))
    return count


def revelations(wallet: Wallet, labels: LabelFile | None) -> list[Revelation]:
    """The wallet's revelations, by name."""
    refs: dict[str, int] = {}
    for r in labels.records if labels else ():
        for name in read_rev_tags(str(r.get("label", "")), r["ref"])[0]:
            refs[name] = refs.get(name, 0) + 1
    graph = AncestryGraph(wallet)
    unspent = set(wallet.unspent())
    result = []
    for name in sorted(set(refs) | set(wallet.revealed)):
        covered = {c for c in graph.revealed_set(name) if not graph.is_virtual(c)}
        result.append(
            Revelation(name, refs.get(name, 0), len(covered), len(covered & unspent))
        )
    return result


def _own(wallet: Wallet) -> tuple[set[str], set[str], set[str]]:
    refs: set[str] = set()
    txs: set[str] = set()
    addresses: set[str] = set()
    for tx in wallet.transactions:
        for pos, out in enumerate(tx.outputs):
            if not out.own:
                continue
            refs.add(output_ref(tx.id, vout_of(out, pos)))
            txs.add(tx.id)
            if out.address is not None:
                addresses.add(out.address)
    return refs, txs, addresses


def _first_ref(
    row: Sequence[str], source: ChainSource | None
) -> tuple[str, str] | None:
    for cell in row:
        if (m := _OUTPOINT.match(cell)) is not None:
            return "output", f"{m.group(1).lower()}:{int(m.group(2))}"
        if _TXID.match(cell):
            return "tx", cell.lower()
        if _is_address(source, cell):
            return "addr", cell
    return None


def _is_address(source: ChainSource | None, text: str) -> bool:
    if source is None:
        # Without the network, anything that looks like one: it only counts
        # if the wallet's history has it.
        return bool(re.match(r"^[a-zA-Z0-9]{25,90}$", text))
    try:
        bdk.Address(text, source.network)
    except Exception:
        return False
    return True


def _is_mine(source: ChainSource | None, address: str) -> bool:
    if source is None:
        return False
    try:
        script = bdk.Address(address, source.network).script_pubkey()
    except Exception:
        return False
    return bool(source.is_mine(script))


def count_data(count: RevealCount) -> dict[str, Any]:
    """``RevealCount`` as JSON."""
    return {
        "added": count.added,
        "already": count.already,
        "foreign": count.foreign,
        "malformed": count.malformed,
    }
