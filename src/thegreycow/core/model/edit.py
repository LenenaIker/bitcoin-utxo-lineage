"""Assumptions for the demo simulator: new transactions on a wallet.

Each function returns a new ``Wallet`` (the model types are immutable) with
one more transaction at the end, and the ids it created. They only build
transactions; the result is checked like any other wallet
(``consistency.check_wallet``, an ``EditError`` here), and what it means for
privacy is, as always, the engine's business.

Ids are generated so they never clash: ``d1, d2...`` for deposits,
``cj1...`` for rounds, ``p1...`` for payments, ``c1...`` for consolidations,
``<class>-1...`` for founders (``KYC-1``), and ``<tx>:<n>`` for outputs.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from thegreycow.core.model.consistency import WalletError, check_wallet
from thegreycow.core.model.domain import (
    Founder,
    FounderClass,
    Output,
    RoundInfo,
    Tx,
    TxType,
    Wallet,
)


class EditError(ValueError):
    """An edit that would leave the wallet inconsistent, such as inputs that do not
    cover the outputs."""

    pass


@dataclass(frozen=True)
class Edit:
    """A wallet with one transaction added (``add_deposit``, ``add_round``,
    ``add_payment`` and the like)."""

    wallet: Wallet
    tx: str
    outputs: tuple[str, ...]
    """Own outputs created, in order."""


def add_deposit(
    wallet: Wallet,
    amount: int,
    cls: FounderClass | None,
    provider: str | None = None,
) -> Edit:
    """A coin received from outside; ``cls`` None leaves it unlabelled."""
    _positive(amount, "amount")
    tid = _next_id(wallet, "d")
    founders = dict(wallet.founders)
    founder = None
    if cls is not None:
        founder = _next_founder(wallet, cls)
        founders[founder] = Founder(founder, cls, provider=provider)
    out = Output(f"{tid}:0", amount, True, founder=founder, vout=0)
    tx = Tx(tid, TxType.RECEIVE, (), (out,))
    return _append(replace(wallet, founders=founders), tx)


def add_round(
    wallet: Wallet,
    inputs: Sequence[str],
    *,
    denomination: int,
    own_outputs: int,
    k: int,
    foreign_inputs: int,
    fee: int = 0,
    coordinator: str | None = None,
    foreign_from: Mapping[str, Mapping[int, int]] | None = None,
) -> Edit:
    """A coinjoin: ``own_outputs`` equal outputs of ``denomination`` among
    ``k`` in the round, and the rest of the inputs (less ``fee``) as change.
    ``foreign_from`` says how many foreign inputs are foreign equal outputs
    of earlier rounds (remixes), as in the wallet file."""
    total = _inputs_total(wallet, inputs)
    _positive(denomination, "denomination")
    _positive(own_outputs, "own outputs")
    if k <= own_outputs:
        raise EditError("k must exceed the own outputs (someone else mixes too)")
    _positive(foreign_inputs, "foreign inputs")
    change = total - own_outputs * denomination - fee
    if change < 0:
        raise EditError("the inputs do not cover the outputs and the fee")
    tid = _next_id(wallet, "cj")
    outs = [
        Output(f"{tid}:{i}", denomination, True, vout=i) for i in range(own_outputs)
    ]
    if change > 0:
        outs.append(Output(f"{tid}:{own_outputs}", change, True, vout=own_outputs))
    info = RoundInfo(
        k={denomination: k},
        foreign_inputs=foreign_inputs,
        coordinator=coordinator,
        foreign_from={s: dict(c) for s, c in (foreign_from or {}).items()},
    )
    return _append(
        wallet, Tx(tid, TxType.COINJOIN, tuple(inputs), tuple(outs), round=info)
    )


def add_payment(
    wallet: Wallet,
    inputs: Sequence[str],
    amount: int,
    *,
    fee: int = 0,
    address: str | None = None,
) -> Edit:
    """A payment to someone else, with the rest back as our change."""
    total = _inputs_total(wallet, inputs)
    _positive(amount, "amount")
    change = total - amount - fee
    if change < 0:
        raise EditError("the inputs do not cover the payment and the fee")
    tid = _next_id(wallet, "p")
    outs = [Output(f"{tid}:0", amount, False, address=address, vout=0)]
    if change > 0:
        outs.append(Output(f"{tid}:1", change, True, vout=1))
    return _append(wallet, Tx(tid, TxType.NORMAL, tuple(inputs), tuple(outs)))


def add_consolidation(wallet: Wallet, inputs: Sequence[str], *, fee: int = 0) -> Edit:
    """Several own coins merged into one."""
    total = _inputs_total(wallet, inputs)
    if total - fee <= 0:
        raise EditError("the fee takes the whole consolidation")
    tid = _next_id(wallet, "c")
    out = Output(f"{tid}:0", total - fee, True, vout=0)
    return _append(wallet, Tx(tid, TxType.NORMAL, tuple(inputs), (out,)))


def _append(wallet: Wallet, tx: Tx) -> Edit:
    new = replace(wallet, transactions=(*wallet.transactions, tx))
    try:
        check_wallet(new, check_amounts=False)
    except WalletError as exc:
        raise EditError(str(exc)) from exc
    return Edit(new, tx.id, tuple(o.id for o in tx.outputs if o.own))


def _inputs_total(wallet: Wallet, inputs: Sequence[str]) -> int:
    if not inputs:
        raise EditError("pick at least one coin")
    if len(set(inputs)) != len(inputs):
        raise EditError("a coin appears twice")
    unspent = set(wallet.unspent())
    outputs = wallet.outputs()
    for coin in inputs:
        if coin not in unspent:
            raise EditError(f"{coin} is not an unspent own coin")
    return sum(outputs[c][1].amount for c in inputs)


def _positive(value: int, what: str) -> None:
    if value <= 0:
        raise EditError(f"{what} must be positive")


def _next_id(wallet: Wallet, prefix: str) -> str:
    taken = {tx.id for tx in wallet.transactions} | set(wallet.outputs())
    n = 1
    while f"{prefix}{n}" in taken:
        n += 1
    return f"{prefix}{n}"


def _next_founder(wallet: Wallet, cls: FounderClass) -> str:
    """Named after its class, so a sentence about an unnamed provider still
    says something ("F2F-anon-1")."""
    n = 1
    while f"{cls.value}-{n}" in wallet.founders:
        n += 1
    return f"{cls.value}-{n}"
