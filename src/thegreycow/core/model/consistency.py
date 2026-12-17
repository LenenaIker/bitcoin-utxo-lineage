"""Consistency of a wallet: what every wallet must satisfy before the engine
reads it.

The graph and the engine rely on it: transaction and output ids are unique,
a transaction only spends earlier own outputs once (so the graph is
acyclic and ``Wallet.waiting_confirmation`` can walk it in order), founders
exist, rounds are coherent and the trail cuts are consistent
(``cuts.problems``).

Every path that builds a wallet checks it: wallet files
(``wallet_file.parse``), the store (``Store.save_wallet``), the demo's
edits (``edit``) and the desktop session. It is not a check of
``Wallet.__post_init__``: the label reader builds inconsistent wallets on
purpose to find the coin to drop, and synced wallets skip the amount check.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping

from thegreycow.core.cuts.cuts import problems as cut_problems
from thegreycow.core.model.domain import (
    REVELATION_NAME,
    FounderClass,
    Output,
    Tx,
    TxType,
    Wallet,
)


class WalletError(ValueError):
    """The wallet breaks one of the model's invariants."""


def check_wallet(wallet: Wallet, *, check_amounts: bool = True) -> None:
    """Raise ``WalletError`` if the wallet is inconsistent.

    ``check_amounts`` rejects a normal transaction whose outputs exceed its own
    inputs, and a payjoin whose own outputs exceed its own inputs plus the
    incoming sats: a typo in a wallet file. Synced wallets skip it (their
    amounts come from the chain).
    """
    out_counts = Counter(out.id for tx in wallet.transactions for out in tx.outputs)
    dup_outputs = sorted(oid for oid, n in out_counts.items() if n > 1)
    if dup_outputs:
        raise WalletError(f"duplicate output ids: {', '.join(dup_outputs)}")
    tx_counts = Counter(tx.id for tx in wallet.transactions)
    dup_txs = sorted(tid for tid, n in tx_counts.items() if n > 1)
    if dup_txs:
        raise WalletError(f"duplicate transaction ids: {', '.join(dup_txs)}")

    seen: dict[str, Output] = {}
    spent: set[str] = set()
    rounds: dict[str, Tx] = {}
    for tx in wallet.transactions:
        vouts = [o.vout for o in tx.outputs if o.vout is not None]
        if len(vouts) != len(set(vouts)):
            raise WalletError(f"{tx.id}: duplicate vout")
        if tx.type is TxType.RECEIVE:
            if tx.inputs:
                raise WalletError(f"{tx.id}: a receive has no own inputs")
            for out in tx.outputs:
                if not out.own:
                    raise WalletError(f"{tx.id}: receive outputs must be own")
                if out.founder is not None and out.founder not in wallet.founders:
                    raise WalletError(f"{out.id}: unknown founder {out.founder}")
        else:
            if not tx.inputs:
                raise WalletError(f"{tx.id}: needs at least one own input")
            founder = tx.incoming.founder if tx.incoming is not None else None
            if founder is not None and founder not in wallet.founders:
                raise WalletError(f"{tx.id}: unknown founder {founder}")
            for out in tx.outputs:
                if out.founder is not None:
                    raise WalletError(f"{out.id}: only receive outputs carry a founder")
        for inp in tx.inputs:
            if inp not in seen:
                raise WalletError(f"{tx.id}: input {inp} is not an earlier own output")
            if inp in spent:
                raise WalletError(f"{tx.id}: input {inp} is already spent")
            spent.add(inp)
        if check_amounts and tx.type is TxType.NORMAL:
            total_in = sum(seen[i].amount for i in tx.inputs)
            total_out = sum(o.amount for o in tx.outputs)
            if total_out > total_in:
                raise WalletError(f"{tx.id}: outputs exceed inputs")
        if check_amounts and tx.type is TxType.PAYJOIN:
            total_in = sum(seen[i].amount for i in tx.inputs)
            if tx.incoming is not None:
                total_in += tx.incoming.amount
            own_out = sum(o.amount for o in tx.outputs if o.own)
            if own_out > total_in:
                raise WalletError(
                    f"{tx.id}: own outputs exceed own inputs plus incoming"
                )
        if (tx.type is TxType.COINJOIN) != (tx.round is not None):
            # The engine reads a coinjoin's round, and only a coinjoin's.
            if tx.round is None:
                raise WalletError(f"{tx.id}: a coinjoin needs k and foreign_inputs")
            raise WalletError(f"{tx.id}: only a coinjoin has round data")
        if tx.round is not None:
            _validate_round(tx)
            _validate_foreign_from(tx, rounds)
            rounds[tx.id] = tx
        for out in tx.outputs:
            if out.own:
                seen[out.id] = out
    errors = cut_problems(wallet)
    if errors:
        raise WalletError(errors[0])
    for labelled in wallet.founders.values():
        if labelled.cls is FounderClass.REV:
            raise WalletError(
                f"{labelled.id}: REV is not an origin; reveal coins instead"
            )
    for name, coins in wallet.revealed.items():
        if not REVELATION_NAME.match(name):
            raise WalletError(f"revelation {name}: bad name")
        for coin in sorted(coins):
            if coin not in seen:
                raise WalletError(f"revelation {name}: {coin} is not an own output")


def _validate_round(tx: Tx) -> None:
    assert tx.round is not None
    own_per_den = Counter(
        o.amount for o in tx.outputs if o.own and o.amount in tx.round.k
    )
    for den, k in tx.round.k.items():
        if own_per_den[den] > k:
            raise WalletError(f"{tx.id}: more own outputs of {den} than k={k}")
    for den, kp in tx.round.k_pair.items():
        if den not in tx.round.k:
            raise WalletError(f"{tx.id}: k_pair for {den} without k")
        if kp > tx.round.k[den]:
            raise WalletError(f"{tx.id}: k_pair of {den} exceeds k")
    if not any(o.own and o.amount in tx.round.k for o in tx.outputs):
        raise WalletError(f"{tx.id}: no own output at any denomination of k")


def _validate_foreign_from(tx: Tx, earlier_rounds: Mapping[str, Tx]) -> None:
    assert tx.round is not None
    total = 0
    for src, counts in tx.round.foreign_from.items():
        if src not in earlier_rounds:
            raise WalletError(f"{tx.id}: foreign_from {src} is not an earlier coinjoin")
        prev = earlier_rounds[src]
        assert prev.round is not None
        for amount, n in counts.items():
            if amount not in prev.round.k:
                raise WalletError(f"{tx.id}: {src} has no denomination {amount}")
            own = sum(1 for o in prev.outputs if o.own and o.amount == amount)
            if n > prev.round.k[amount] - own:
                raise WalletError(
                    f"{tx.id}: {src} has fewer than {n} foreign outputs of {amount}"
                )
            total += n
    if total > tx.round.foreign_inputs:
        raise WalletError(f"{tx.id}: foreign_from exceeds foreign_inputs")
