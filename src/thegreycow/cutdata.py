"""Roundtrips (cuts in the code and the labels) on a data directory: what
``tgc roundtrip`` and the app do.
Periphery: it reaches the core only through
``thegreycow.core``.

A cut lives in the BIP-329 labels (``bip329``): ``tgc:return:ID:KIND`` on
the return address, ``tgc:cut:ID:KIND`` on each coin sent and
``tgc:return:ID`` on a return that did not come to the reserved address.
TheGreyCow never reveals addresses: the return address comes from the
user's own wallet, so that wallet does not hand it to someone else.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

import bdkpython as bdk

from thegreycow.bip329 import CUT_TAG, RETURN_TAG, output_ref, vout_of
from thegreycow.core import (
    CUT_ID,
    AncestryGraph,
    CutFee,
    CutKind,
    CutOffer,
    FeePlan,
    Profile,
    Report,
    Settings,
    Verdict,
    Wallet,
    cut_status,
    evaluate_cut,
    fee_for,
    find_cut,
    script_type,
    tx_weight,
)
from thegreycow.datadir import DataDirError, build_psbt
from thegreycow.psbt import Built
from thegreycow.store import Store
from thegreycow.sync import ChainSource


def refs(wallet: Wallet) -> dict[str, str]:
    """Coin id -> its BIP-329 ``output`` ref."""
    return {
        out.id: output_ref(tx.id, vout_of(out, pos))
        for tx in wallet.transactions
        for pos, out in enumerate(tx.outputs)
    }


def _word(prefix: str, cut_id: str, kind: CutKind | None) -> str:
    return f"{prefix}{cut_id}" + (f":{kind.value}" if kind is not None else "")


def _set_word(
    store: Store, rtype: str, ref: str, prefix: str, word: str | None
) -> None:
    """Replace the words of a label record that start with ``prefix``
    (``CUT_TAG`` or ``RETURN_TAG``) with ``word`` (or none), keeping
    everything else: the return of one cut keeps its mark when it is sent to
    another ("Revision del nucleo", D2)."""
    _edit_words(store, rtype, ref, lambda w: w.startswith(prefix), word)


def _edit_words(
    store: Store,
    rtype: str,
    ref: str,
    drop: Callable[[str], bool],
    word: str | None,
) -> None:
    """Remove the words for which ``drop`` (on the lower-case word) is true,
    and add ``word``."""
    labels = store.labels()
    old = labels.find(rtype, ref) if labels else None
    record: dict[str, Any] = dict(old) if old else {"type": rtype, "ref": ref}
    words = [w for w in str(record.get("label", "")).split() if not drop(w.lower())]
    if word is not None:
        words.append(word)
    record["label"] = " ".join(words)
    store.upsert_label(record)


def _of_cut(cut_id: str) -> Callable[[str], bool]:
    """True for the cut words (sent or return) of cut ``cut_id``."""

    def mine(low: str) -> bool:
        return low.startswith((CUT_TAG, RETURN_TAG)) and low.split(":")[2:3] == [cut_id]

    return mine


def _check_id(cut_id: str) -> None:
    if not CUT_ID.match(cut_id):
        raise DataDirError("cli_cut_bad_id", id=cut_id)


def new_cut(
    store: Store,
    source: ChainSource | None,
    cut_id: str,
    kind: CutKind,
    address: str,
) -> None:
    """Reserve ``address`` (own, unused) as the return address of a new cut."""
    _check_id(cut_id)
    wallet = store.load().wallet
    if find_cut(wallet, cut_id) is not None:
        raise DataDirError("cli_cut_exists", id=cut_id)
    if address in AncestryGraph(wallet).used_addresses():
        raise DataDirError("cli_cut_used_address", address=address)
    # A cut is a label of its return address: a second cut on the same
    # address would replace the first one.
    reserved = next((c.id for c in wallet.cuts if address in c.addresses), None)
    if reserved is not None:
        raise DataDirError("cli_cut_reserved_address", address=address, id=reserved)
    if source is not None:
        try:
            script = bdk.Address(address, source.network).script_pubkey()
        except Exception:
            raise DataDirError("cli_cut_bad_address", address=address) from None
        if not source.is_mine(script):
            raise DataDirError("cli_cut_not_mine", address=address)
    _set_word(store, "addr", address, RETURN_TAG, _word(RETURN_TAG, cut_id, kind))


def sweep_fees(wallet: Wallet, coin: str, destination: str, feerate: float) -> FeePlan:
    """One input, one output, no change."""
    out = wallet.outputs()[coin][1]
    weight = tx_weight([script_type(out.address)], [script_type(destination)])
    fee = fee_for(weight, feerate)
    return FeePlan(fee=fee, change=0, change_cost=0, weight=weight)


def check_send(
    store: Store, profile: Profile, cut_id: str, coin: str, lang: str
) -> Report:
    wallet = store.load().wallet
    if find_cut(wallet, cut_id) is None:
        raise DataDirError("cli_cut_unknown", id=cut_id)
    if coin not in wallet.unspent():
        raise DataDirError("cli_unknown_ref", ref=coin)
    return evaluate_cut(wallet, [coin], profile, cut=cut_id, lang=lang)


def send_to_cut(
    store: Store,
    source: ChainSource,
    profile: Profile,
    cut_id: str,
    coin: str,
    destination: str,
    feerate: float,
    lang: str,
) -> tuple[Report, Built | None, int]:
    """Check ``coin`` for cut ``cut_id`` and, unless it blocks, mark it as
    sent there and build the PSBT that sends it whole to ``destination``.
    Returns the report, the PSBT and the amount sent."""
    report = check_send(store, profile, cut_id, coin, lang)
    wallet = store.load().wallet
    fees = sweep_fees(wallet, coin, destination, feerate)
    amount = wallet.outputs()[coin][1].amount - fees.fee
    if report.verdict is Verdict.BLOCK or amount <= 0:
        return report, None, max(amount, 0)
    cut = find_cut(wallet, cut_id)
    assert cut is not None
    built = build_psbt(store, source, [coin], destination, amount, fees, report)
    _set_word(
        store,
        "output",
        refs(wallet)[coin],
        CUT_TAG,
        _word(CUT_TAG, cut_id, cut.kind),
    )
    return report, built, amount


def mark_return(store: Store, cut_id: str, coin: str) -> None:
    """Declare deposit ``coin`` (txid:vout) a return of cut ``cut_id``."""
    wallet = store.load().wallet
    if find_cut(wallet, cut_id) is None:
        raise DataDirError("cli_cut_unknown", id=cut_id)
    by_ref = {r: c for c, r in refs(wallet).items()}
    model_id = by_ref.get(coin, coin)
    deposits = {
        out.id
        for tx in wallet.transactions
        if not tx.inputs
        for out in tx.outputs
        if out.own
    }
    if model_id not in deposits:
        raise DataDirError("cli_unknown_ref", ref=coin)
    _set_word(
        store,
        "output",
        refs(wallet)[model_id],
        RETURN_TAG,
        _word(RETURN_TAG, cut_id, None),
    )


def drop_cut(store: Store, cut_id: str) -> None:
    """Forget a cut that has sent nothing yet. Its returns, if any (an
    orphan cut), become plain deposits again."""
    wallet = store.load().wallet
    cut = find_cut(wallet, cut_id)
    if cut is None:
        raise DataDirError("cli_cut_unknown", id=cut_id)
    if cut_status(wallet, cut).outgoing:
        raise DataDirError("cli_cut_not_planned", id=cut_id)
    labels = store.labels()
    mine = _of_cut(cut_id)
    for record in labels.records if labels else ():
        if any(mine(w.lower()) for w in str(record.get("label", "")).split()):
            # Only this cut's words: a return of another cut keeps its mark.
            _edit_words(store, record["type"], record["ref"], mine, None)


def configure(store: Store, changes: Mapping[str, Any]) -> Settings:
    """Change the cut settings of the wallet; ``None`` resets one. Keys:
    ``min_wait``, ``tolerance``, ``min_amount``, ``offer`` (a ``CutOffer``),
    ``planned`` and ``fees`` (a mapping of ``CutKind`` to ``CutFee`` or
    None)."""
    settings = store.load_wallet().settings
    updates: dict[str, Any] = {}
    names = {
        "min_wait": "cut_min_wait_blocks",
        "tolerance": "cut_amount_tolerance",
        "min_amount": "cut_min_amount",
        "offer": "cut_offer",
        "planned": "planned_payment",
    }
    for key, field in names.items():
        if key in changes:
            updates[field] = changes[key]
    if "fees" in changes:
        fees: dict[CutKind, CutFee] = dict(settings.cut_fees)
        for kind, fee in changes["fees"].items():
            if fee is None:
                fees.pop(kind, None)
            else:
                fees[kind] = fee
        updates["cut_fees"] = fees
    tol = updates.get("cut_amount_tolerance")
    if tol is not None and not 0 <= tol < 1:
        raise DataDirError("cli_cut_bad_setting", setting="tolerance")
    for field in ("cut_min_wait_blocks", "cut_min_amount", "planned_payment"):
        value = updates.get(field)
        if value is not None and value < 0:
            raise DataDirError("cli_cut_bad_setting", setting=field)
    offer = updates.get("cut_offer")
    if offer is not None and not isinstance(offer, CutOffer):
        raise DataDirError("cli_cut_bad_setting", setting="offer")
    new = replace(settings, **updates)
    store.save_settings(new)
    return new
