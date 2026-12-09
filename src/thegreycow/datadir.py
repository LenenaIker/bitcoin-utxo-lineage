"""Operations on a data directory, shared by ``tgc`` and the app.

A data directory (``tgc init``) holds the encrypted store, which also keeps
BDK's state; one made by v0.2 to v0.6 holds a plain store and the BDK
databases until ``tgc encrypt`` (``encrypt``, ``finish_encrypt``). What
the CLI commands do with it (create it, label a deposit, confirm or reject a
coinjoin candidate, list the candidates, build a PSBT, import labels) lives
here so that the desktop app does exactly the same. Periphery: it reaches the
core only through ``thegreycow.core``.

Errors the user can fix raise ``DataDirError`` with a message key, so each
interface words it in its own language.
"""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from thegreycow.bip329 import (
    TAG_PREFIX,
    LabelFile,
    LabelWarning,
    WarningKind,
    label_texts,
    read_tag,
)
from thegreycow.core import (
    ORIGIN_CLASSES,
    AncestryGraph,
    FeePlan,
    Report,
    ScriptType,
    Suggestion,
    TxType,
    Verdict,
    Wallet,
    coin_id,
    descriptor_type,
    is_payee_founder,
    message,
    payee_founder,
    payjoin_merge,
    payjoin_root,
    payjoin_txid,
    suggest,
)
from thegreycow.errors import LocalizedError
from thegreycow.files import create_private, write_private
from thegreycow.psbt import Built, build
from thegreycow.store import (
    DB_NAME,
    CoinjoinStatus,
    Store,
    WrongPassword,
    encrypt_copy,
    is_plaintext,
)
from thegreycow.sync import (
    ChainConfig,
    ChainSource,
    apply_chain,
    check_config,
    load_config,
    save_config,
)


class DataDirError(LocalizedError):
    """A user error on a data directory, as a message key and its fields;
    ``str()`` is the key."""

    @staticmethod
    def _plain(key: str, fields: dict[str, Any]) -> str:
        return key


@dataclass(frozen=True)
class CandidateRow:
    """A coinjoin candidate as ``tgc coinjoin list`` shows it."""

    txid: str
    status: CoinjoinStatus
    coordinator: str | None
    own_inputs: int
    foreign_inputs: int
    k: dict[int, int]
    """Equal outputs: amount and how many (two or more)."""


ENCRYPTING = DB_NAME + ".encrypting"
"""The encrypted copy ``encrypt`` writes before ``finish_encrypt``."""


def has_store(path: Path) -> bool:
    return (path / DB_NAME).exists()


def is_plain(path: Path) -> bool:
    """A data directory of v0.2 to v0.6, not encrypted yet."""
    return is_plaintext(path / DB_NAME)


def initialized(path: Path, password: str = "") -> bool:
    if not has_store(path):
        return False
    with open_store(path, password, check_config=False) as store:
        return load_config(store) is not None


def create(path: Path, config: ChainConfig, password: str) -> None:
    """``tgc init``: refuses an initialized directory and descriptors with
    private keys (``DescriptorError``). The store is encrypted with
    ``password``, which may be empty."""
    check_config(config)
    if has_store(path):
        try:
            done = initialized(path, password)
        except DataDirError:
            done = True  # someone else's password: it is in use
        if done:
            raise DataDirError("cli_already_initialized", path=path)
    with open_store(path, password, check_config=False, new=True) as store:
        save_config(store, config)
        ChainSource(store, config)  # stores BDK's initial state


def open_store(
    path: Path, password: str, *, check_config: bool = True, new: bool = False
) -> Store:
    """The store of an initialized directory; the caller closes it."""
    if not new and not has_store(path):
        raise DataDirError("cli_not_initialized", path=path)
    try:
        store = Store.open_dir(path, password)
    except WrongPassword:
        raise DataDirError("store_wrong_password", path=path) from None
    if check_config and load_config(store) is None:
        store.close()
        raise DataDirError("cli_not_initialized", path=path)
    return store


def plain_files(path: Path) -> list[Path]:
    """What ``finish_encrypt`` deletes: the plain store, if it is still
    there, and the BDK databases of v0.2 to v0.6 with their journals."""
    found = [path / DB_NAME] if is_plain(path) else []
    found += sorted(path.glob("bdk-*.sqlite*"))
    found += sorted(p for p in path.glob(DB_NAME + "-*") if p.name != ENCRYPTING)
    return found


def encrypt(path: Path, password: str) -> list[Path]:
    """First half of ``tgc encrypt``: an encrypted copy of the plain store,
    checked table by table, next to it. Nothing is deleted. Returns the
    files ``finish_encrypt`` would delete (none: already encrypted)."""
    if not has_store(path):
        raise DataDirError("cli_not_initialized", path=path)
    if is_plain(path):
        encrypt_copy(path / DB_NAME, path / ENCRYPTING, password)
        with Store(path / ENCRYPTING, password) as copy:
            if load_config(copy) is None:
                raise DataDirError("cli_not_initialized", path=path)
    return plain_files(path)


def finish_encrypt(path: Path) -> None:
    """Second half, once the user agrees: the encrypted copy takes the
    store's place (one rename, so a cut leaves one or the other whole) and
    the plain files go. BDK's state is not carried over: ``tgc sync`` scans
    the whole chain every time, so the next sync rebuilds it."""
    copy = path / ENCRYPTING
    if copy.exists():
        os.replace(copy, path / DB_NAME)
    for file in plain_files(path):
        file.unlink(missing_ok=True)


def discard_encrypt(path: Path) -> None:
    """The user said no: the copy goes, the plain store stays."""
    (path / ENCRYPTING).unlink(missing_ok=True)


def config_of(store: Store) -> ChainConfig:
    config = load_config(store)
    if config is None:
        raise DataDirError("cli_not_initialized", path=store.path.parent)
    return config


def change_types(store: Store) -> tuple[ScriptType, ...]:
    """The script types the wallet can make change with, one per descriptor."""
    return tuple(descriptor_type(d) for d in config_of(store).descriptors)


def unlabelled(wallet: Wallet) -> list[str]:
    """Own deposit outputs without an origin class, and the virtual root
    (``txid:payjoin``) of each received payjoin whose incoming sats are not
    labelled. The return of a trail cut is not one: its origin comes from
    what was sent."""
    graph = AncestryGraph(wallet)
    found = [
        o.id
        for t in wallet.transactions
        if t.type is TxType.RECEIVE
        for o in t.outputs
        if o.own and o.founder is None and not graph.is_cut_return(o.id)
    ]
    found += [
        payjoin_root(t.id)
        for t in wallet.transactions
        if t.incoming is not None and t.incoming.founder is None
    ]
    found += [p for p in payments(wallet) if p not in wallet.founders]
    return sorted(found)


def payments(wallet: Wallet) -> list[str]:
    """``payee_founder`` of every payment with change: whom the user paid is
    a task until declared."""
    graph = AncestryGraph(wallet)
    return sorted(
        payee_founder(graph.created_by(c).id)
        for c in graph.coins()
        if not graph.is_virtual(c) and graph.is_payment_change(c)
    )


def deposits(wallet: Wallet) -> list[str]:
    """What can be labelled: deposit txids and their own outputs, and each
    received payjoin by its txid or its virtual root (both label the tx
    record, which names the founder of the incoming sats)."""
    refs: list[str] = []
    for t in wallet.transactions:
        if t.type is TxType.RECEIVE:
            refs.append(t.id)
            refs.extend(o.id for o in t.outputs if o.own)
        elif t.incoming is not None:
            refs += [t.id, payjoin_root(t.id)]
    refs += payments(wallet)
    return refs


def label(store: Store, ref: str, tag: str) -> dict[str, Any]:
    """``tgc label``: add ``tgc:<tag>`` to the BIP-329 label of a deposit
    (a txid labels every own output of it) and keep the user's words."""
    tag_text = f"{TAG_PREFIX}{tag}"
    parsed, _ = read_tag(tag_text, ref)
    if parsed is None:
        cls = tag.split(":", 1)[0]
        classes = ", ".join(c.value for c in ORIGIN_CLASSES)
        raise DataDirError("cli_bad_class", cls=cls, classes=classes)
    if ref not in deposits(store.load_wallet()):
        raise DataDirError("cli_unknown_ref", ref=ref)
    ref = payjoin_txid(ref) or ref
    if is_payee_founder(ref):
        ref = ref.rpartition(":")[0]  # the payment's tx record
    rtype = "output" if ":" in ref else "tx"
    labels = store.labels()
    old = labels.find(rtype, ref) if labels else None
    record = dict(old) if old else {"type": rtype, "ref": ref}
    words = [
        w
        for w in str(record.get("label", "")).split()
        if not w.lower().startswith(TAG_PREFIX)
    ]
    record["label"] = " ".join([*words, tag_text])
    store.upsert_label(record)
    return record


def payjoin_note(store: Store, ref: str, lang: str) -> str | None:
    """After labelling a received payjoin: the informative line when it
    joined groups."""
    txid = payjoin_txid(ref) or ref
    wallet = store.load().wallet
    if txid not in {t.id for t in wallet.transactions}:
        return None
    merged = payjoin_merge(wallet, txid)
    if merged is None:
        return None
    own, incoming = merged
    return message(
        "payjoin_merged_groups",
        lang,
        txid=txid,
        own=int(own),
        incoming=int(incoming),
        result=int(max(own, incoming)),
    )


def suggestions(store: Store, lang: str) -> dict[str, list[Suggestion]]:
    """Class suggestions for every unlabelled deposit output, by coin."""
    wf = store.load()
    return suggest(wf.wallet, label_texts(wf.wallet, wf.labels), lang=lang)


def suggestions_for(store: Store, ref: str, lang: str) -> list[Suggestion]:
    """The suggestions of a coin, or for a deposit txid those that every
    unlabelled own output of it shares (so the txid can take the tag)."""
    wallet = store.load().wallet
    if ref not in deposits(wallet):
        raise DataDirError("cli_unknown_ref", ref=ref)
    found = suggestions(store, lang)
    if ":" in ref:
        return found.get(ref, [])
    tx = wallet.tx(ref)
    waiting = [o.id for o in tx.outputs if o.own and o.founder is None]
    if not waiting:
        return []
    first = found.get(waiting[0], [])
    shared = [
        sg
        for sg in first
        if all(any(o.tag == sg.tag for o in found.get(c, [])) for c in waiting[1:])
    ]
    seen: set[str] = set()
    unique = []
    for sg in shared:
        if sg.tag not in seen:
            seen.add(sg.tag)
            unique.append(sg)
    return unique


def accept(
    store: Store, ref: str, n: int, lang: str
) -> tuple[Suggestion, dict[str, Any]]:
    """Label ``ref`` with its suggestion number ``n`` (from 1): the
    suggestion and the BIP-329 record as it is now."""
    found = suggestions_for(store, ref, lang)
    if not found:
        raise DataDirError("cli_no_suggestions", ref=ref)
    if not 1 <= n <= len(found):
        raise DataDirError("cli_bad_suggestion", ref=ref, n=n, count=len(found))
    chosen = found[n - 1]
    return chosen, label(store, ref, chosen.tag)


def import_labels(store: Store, labels: LabelFile) -> None:
    """Keep every record of a BIP-329 file (the wallet is rebuilt from them
    on the next load)."""
    for record in labels.records:
        store.upsert_label(record)


def kept_until_sync(warnings: Sequence[LabelWarning]) -> list[str]:
    """Refs of imported labels the wallet does not have yet. In a data
    directory every record is kept, so they apply once a sync brings their
    coins: not an error, unlike in a wallet file."""
    return [w.ref for w in warnings if w.kind is WarningKind.UNKNOWN_REF]


def pending(store: Store) -> frozenset[str]:
    """Coinjoin candidates the user has not confirmed or rejected yet."""
    return frozenset(
        txid
        for txid, cand in store.candidates().items()
        if cand.status is CoinjoinStatus.PENDING
    )


def set_candidate(
    store: Store,
    source: ChainSource,
    txid: str,
    status: CoinjoinStatus,
    coordinator: str | None = None,
) -> None:
    """``tgc coinjoin confirm|reject``: record the verdict and convert the
    chain again with it."""
    if txid not in store.candidates():
        raise DataDirError("cli_not_candidate", txid=txid)
    store.set_candidate(txid, status, coordinator)
    tip = store.load_wallet().tip_height or source.tip_height()
    apply_chain(store, source.chain_txs(), tip)


def candidates(store: Store, source: ChainSource) -> list[CandidateRow]:
    """``tgc coinjoin list``: every candidate with its own and foreign
    inputs and its equal outputs, by txid."""
    wallet = store.load_wallet()
    own = {o.id for t in wallet.transactions for o in t.outputs if o.own}
    chain = {t.txid: t for t in source.chain_txs()}
    rows = []
    for txid, cand in sorted(store.candidates().items()):
        ctx = chain.get(txid)
        own_in = (
            sum(1 for i in ctx.inputs if coin_id(i.txid, i.vout) in own) if ctx else 0
        )
        amounts = Counter(o.amount for o in ctx.outputs) if ctx else Counter()
        rows.append(
            CandidateRow(
                txid=txid,
                status=cand.status,
                coordinator=cand.coordinator,
                own_inputs=own_in,
                foreign_inputs=(len(ctx.inputs) - own_in) if ctx else 0,
                k={a: n for a, n in sorted(amounts.items()) if n >= 2},
            )
        )
    return rows


def record_accepted(store: Store, coins: Sequence[str], report: Report) -> None:
    """Each warning the user goes ahead with is kept in the coin's history."""
    shown = [f for f in report.findings if f.verdict > Verdict.PERMIT]
    for finding, text in zip(shown, report.explanations, strict=False):
        store.record_warning(
            ",".join(coins),
            finding.rule,
            finding.verdict.name.lower(),
            text,
            accepted=True,
        )


def build_psbt(
    store: Store,
    source: ChainSource,
    coins: Sequence[str],
    destination: str,
    amount: int,
    fees: FeePlan,
    report: Report,
) -> Built:
    """The unsigned PSBT of a chosen combination; its warnings are recorded
    as accepted, since the user goes ahead with them."""
    built = build(source, coins, destination, amount, fees)
    record_accepted(store, coins, report)
    return built


def write_psbt(built: Built, path: Path, *, binary: bool = False) -> None:
    if binary:
        create_private(path)
        built.psbt.write_to_file(str(path))
    else:
        write_private(path, built.psbt.serialize() + "\n", encoding="ascii")
