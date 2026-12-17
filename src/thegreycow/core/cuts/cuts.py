"""Trail cuts: coins sent out to a service that unlinks them, and what came
back. The user reads "roundtrip" (``tgc roundtrip``); the code, the labels and
the wallet files say "cut".

A cut is declared with ``tgc:cut:ID`` tags (``bip329``) or in a wallet file.
This module only reads the wallet: the state of each cut, what it paid out
and got back, and whether it is **strong** or **weak**.

A cut is weak when an observer can match the return to what went out:

- **soon**: the first return came less than ``cut_min_wait_blocks`` after
  the last outgoing transaction (one week by default; Béres et al. 2020
  find most linked Tornado Cash users withdraw within a day);
- **amount**: a return transaction is within ``cut_amount_tolerance`` of
  one outgoing amount (5 % by default; a unique value that goes in and comes
  out links them, Kappos et al. 2018, and Haveno's ±5 % obfuscation still
  leaves a median of one candidate, Kopyciok et al. 2025).

Sums of several outgoing amounts are not compared: the analyst would have to
guess the subset among all the service's deposits in the window, and it
would make every consolidation weak.

The graph (``graph.AncestryGraph``) uses the quality: the return of a strong
cut has no parents and inherits the founders of what was sent; the return
of a weak cut, or of one not judged yet, keeps the ancestry of what was sent.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from thegreycow.core.model.domain import (
    Cut,
    CutFee,
    CutKind,
    CutOffer,
    Output,
    Settings,
    Tx,
    TxType,
    Wallet,
)
from thegreycow.core.privacy.verdict import Verdict

DEFAULT_MIN_WAIT_BLOCKS = 1008
"""One week of blocks."""

DEFAULT_AMOUNT_TOLERANCE = 0.05
"""Relative difference under which two amounts match."""

DEFAULT_MIN_AMOUNT = 50_000
"""Smallest coin the planner sends to a cut (an assumption)."""

DEFAULT_FEES: Mapping[CutKind, CutFee] = {
    CutKind.FEDIMINT: CutFee(0.005),
    CutKind.CASHU: CutFee(0.006),
    CutKind.MONERO: CutFee(0.03),
    CutKind.ZCASH: CutFee(0.02),
    CutKind.OTHER: CutFee(0.01),
}
"""Round-trip fees by kind, November 2026 assumptions."""

CUT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,15}$")


class CutState(StrEnum):
    """Where a cut is: planned, open (something went out) or returned."""

    PLANNED = "planned"
    """Nothing sent yet."""
    OPEN = "open"
    """Something went out, nothing came back."""
    RETURNED = "returned"


class CutQuality(StrEnum):
    """How well a cut unlinks what came back from what was sent."""

    NONE = "none"
    """Nothing came back yet."""
    PENDING = "pending"
    """Something is unconfirmed: judged as weak until it confirms."""
    STRONG = "strong"
    WEAK = "weak"
    ORPHAN = "orphan"
    """Returns without anything sent: they are plain unlabelled deposits."""


class WeakReason(StrEnum):
    """Why a cut is weak: the return came too soon after the last coin sent, or its
    amount is too close to what one of them paid."""

    SOON = "soon"
    AMOUNT = "amount"


@dataclass(frozen=True)
class Outgoing:
    """An own coin sent to a cut, in the transaction that paid the service."""

    coin: str
    tx: str
    paid: int
    """Sats the transaction paid to others (the service)."""
    height: int | None


@dataclass(frozen=True)
class Returning:
    """A transaction that brought back coins of a cut."""

    tx: str
    amount: int
    """Sats of this cut's returns in the transaction."""
    height: int | None
    coins: tuple[str, ...]


@dataclass(frozen=True)
class CutStatus:
    """A cut judged against the wallet's transactions: what went out, what came back,
    its quality and, if weak, why."""

    cut: Cut
    state: CutState
    quality: CutQuality
    outgoing: tuple[Outgoing, ...]
    returning: tuple[Returning, ...]
    reasons: tuple[WeakReason, ...] = ()
    wait: int | None = None
    """Blocks from the last outgoing to the first return, when confirmed."""
    matches: tuple[tuple[str, str], ...] = ()
    """(return tx, outgoing coin) pairs whose amounts match."""

    @property
    def unspent_sent(self) -> tuple[str, ...]:
        sent = {o.coin for o in self.outgoing}
        return tuple(c for c in self.cut.sent if c not in sent)

    @property
    def keeps_ancestry(self) -> bool:
        """The return keeps the ancestry of what was sent."""
        return self.quality in (CutQuality.WEAK, CutQuality.PENDING)


def min_wait(settings: Settings) -> int:
    """Blocks a return should wait after the last coin sent: the user's setting, or the
    default."""
    w = settings.cut_min_wait_blocks
    return DEFAULT_MIN_WAIT_BLOCKS if w is None else w


def tolerance(settings: Settings) -> float:
    """Relative difference of amounts below which a return matches what was sent: the
    user's setting, or the default."""
    t = settings.cut_amount_tolerance
    return DEFAULT_AMOUNT_TOLERANCE if t is None else t


def min_amount(settings: Settings) -> int:
    """Smallest coin worth cutting, in sats: the user's setting, or the default."""
    m = settings.cut_min_amount
    return DEFAULT_MIN_AMOUNT if m is None else m


def offer(settings: Settings, profile_base: str) -> CutOffer:
    """When a cut is offered: the setting, or by profile (in Maximum
    privacy, ``strict``, also before a strong warning)."""
    if settings.cut_offer is not None:
        return settings.cut_offer
    return CutOffer.SERIOUS if profile_base == "strict" else CutOffer.BLOCK


def offers_cut(
    settings: Settings, profile_base: str, verdicts: Iterable[Verdict]
) -> bool:
    """Whether a payment whose options got ``verdicts`` is offered a cut:
    when there is no option without a block or, if ``offer`` says so, when
    every option has a strong warning."""
    found = list(verdicts)
    if not found:
        return True
    serious = offer(settings, profile_base) is CutOffer.SERIOUS
    return serious and all(v >= Verdict.STRONG_WARNING for v in found)


def fee_of(settings: Settings, kind: CutKind) -> CutFee:
    """The service fee for ``kind``: the user's setting, or the default."""
    return settings.cut_fees.get(kind, DEFAULT_FEES[kind])


def service_fee(settings: Settings, kind: CutKind, amount: int) -> int:
    """What the service keeps of ``amount`` (rounded up)."""
    fee = fee_of(settings, kind)
    return math.ceil(amount * fee.rate) + fee.fixed


def sent_in(wallet: Wallet) -> dict[str, str]:
    """Coin id -> id of the cut it was sent to. A coin goes to one cut at
    most; a return can go to another one."""
    return {coin: cut.id for cut in wallet.cuts for coin in cut.sent}


def returned_from(wallet: Wallet) -> dict[str, str]:
    """Coin id -> id of the cut it came back from (one at most)."""
    return {coin: cut.id for cut in wallet.cuts for coin in cut.returns}


def find(wallet: Wallet, cut_id: str) -> Cut | None:
    """The cut with this id, or None."""
    for cut in wallet.cuts:
        if cut.id == cut_id:
            return cut
    return None


def statuses(wallet: Wallet) -> dict[str, CutStatus]:
    """Every cut of the wallet judged, by id."""
    spent_by = wallet.spent_by()
    outputs = wallet.outputs()
    return {cut.id: _status(wallet, cut, spent_by, outputs) for cut in wallet.cuts}


def status(wallet: Wallet, cut: Cut) -> CutStatus:
    """``cut`` judged against the wallet's transactions."""
    return _status(wallet, cut, wallet.spent_by(), wallet.outputs())


def _status(
    wallet: Wallet,
    cut: Cut,
    spent_by: Mapping[str, Tx],
    outputs: Mapping[str, tuple[Tx, Output]],
) -> CutStatus:
    outgoing = []
    for coin in cut.sent:
        tx = spent_by.get(coin)
        if tx is None:
            continue
        paid = sum(o.amount for o in tx.outputs if not o.own)
        outgoing.append(Outgoing(coin, tx.id, paid, tx.height))
    by_tx: dict[str, list[str]] = {}
    for coin in cut.returns:
        if coin in outputs:
            by_tx.setdefault(outputs[coin][0].id, []).append(coin)
    returning = []
    for tx_id, coins in by_tx.items():
        tx = outputs[coins[0]][0]
        amount = sum(o.amount for o in tx.outputs if o.id in coins)
        returning.append(Returning(tx_id, amount, tx.height, tuple(coins)))
    if not returning:
        state = CutState.OPEN if outgoing else CutState.PLANNED
        return CutStatus(cut, state, CutQuality.NONE, tuple(outgoing), ())
    if not outgoing:
        return CutStatus(
            cut, CutState.RETURNED, CutQuality.ORPHAN, (), tuple(returning)
        )
    tol = tolerance(wallet.settings)
    matches = tuple(
        (r.tx, o.coin)
        for r in returning
        for o in outgoing
        if abs(r.amount - o.paid) <= tol * o.paid
    )
    heights_out = [o.height for o in outgoing]
    heights_in = [r.height for r in returning]
    wait = None
    if None not in heights_out and None not in heights_in:
        wait = min(h for h in heights_in if h is not None) - max(
            h for h in heights_out if h is not None
        )
    reasons: list[WeakReason] = []
    if wait is not None and wait < min_wait(wallet.settings):
        reasons.append(WeakReason.SOON)
    if matches:
        reasons.append(WeakReason.AMOUNT)
    if reasons:
        quality = CutQuality.WEAK
    elif wait is None:
        quality = CutQuality.PENDING
    else:
        quality = CutQuality.STRONG
    return CutStatus(
        cut,
        CutState.RETURNED,
        quality,
        tuple(outgoing),
        tuple(returning),
        tuple(reasons),
        wait,
        matches,
    )


def problems(wallet: Wallet) -> list[str]:
    """What makes the cuts of a wallet inconsistent, in plain English (for
    wallet files and the store). Empty when they are fine."""
    errors: list[str] = []
    outputs = wallet.outputs()
    index = {tx.id: i for i, tx in enumerate(wallet.transactions)}
    seen_ids: set[str] = set()
    sent_owner: dict[str, str] = {}
    return_owner: dict[str, str] = {}
    for cut in wallet.cuts:
        if not CUT_ID.match(cut.id):
            errors.append(f"cut {cut.id!r}: id must be [a-z0-9-], up to 16")
        if cut.id in seen_ids:
            errors.append(f"cut {cut.id}: repeated id")
        seen_ids.add(cut.id)
        # A coin is sent to one cut and comes back from one cut at most; the
        # return of one cut may be sent to another (D2).
        for coins, owner in ((cut.sent, sent_owner), (cut.returns, return_owner)):
            for coin in coins:
                if coin in owner:
                    errors.append(
                        f"cut {cut.id}: {coin} is already in cut {owner[coin]}"
                    )
                owner[coin] = cut.id
        for coin in cut.sent:
            if coin not in outputs or not outputs[coin][1].own:
                errors.append(f"cut {cut.id}: sent coin {coin} is not an own output")
        for coin in cut.returns:
            if coin not in outputs:
                errors.append(f"cut {cut.id}: return {coin} is not an output")
                continue
            tx, out = outputs[coin]
            if tx.type is not TxType.RECEIVE or not out.own:
                errors.append(f"cut {cut.id}: return {coin} is not a deposit")
                continue
            for sent in cut.sent:
                if sent in outputs and index[outputs[sent][0].id] >= index[tx.id]:
                    errors.append(
                        f"cut {cut.id}: return {coin} comes before sent coin {sent}"
                    )
    return errors
