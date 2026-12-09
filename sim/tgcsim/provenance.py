"""Ground truth: where every satoshi of every coin comes from (measure 2).

A deposit belongs to the group of its founder. A transaction pools its
inputs by amount and every own output takes the same share of each group, so
the fee and the payment leave each group in proportion. A round counts only
the wallet's own inputs. The return of a trail cut carries what was sent to
the cut, split among its returns by amount. Nothing comes from TheGreyCow's
model or from the user's labels of later coins.
"""

from __future__ import annotations

from collections.abc import Mapping

from thegreycow.core import FounderClass, TxType, Wallet

GROUP_OF = {
    FounderClass.KYC: "KYC",
    FounderClass.P2P_TRACE: "P2P",
    FounderClass.F2F_ANON: "cash",
}
"""The three groups of the simulated user; any other class keeps its name."""

UNKNOWN = "unknown"
"""A deposit without a founder that is not the return of a cut."""

Mix = dict[str, float]
"""Group -> sats of a coin."""


def group_of(cls: FounderClass) -> str:
    return GROUP_OF.get(cls, cls.value)


def _scaled(mix: Mapping[str, float], amount: int) -> Mix:
    total = sum(mix.values())
    if total <= 0:
        return {UNKNOWN: float(amount)}
    return {g: v * amount / total for g, v in mix.items()}


def provenance(wallet: Wallet) -> dict[str, Mix]:
    """Coin -> sats of each group, for every own output of the wallet."""
    returns: dict[str, str] = {}
    for cut in wallet.cuts:
        for coin in cut.returns:
            returns[coin] = cut.id
    cut_of = {c.id: c for c in wallet.cuts}
    amounts = {o.id: o.amount for tx in wallet.transactions for o in tx.outputs}
    mix: dict[str, Mix] = {}
    for tx in wallet.transactions:
        if tx.type is TxType.RECEIVE:
            for o in tx.outputs:
                if not o.own:
                    continue
                if o.founder is not None:
                    group = group_of(wallet.founders[o.founder].cls)
                    mix[o.id] = {group: float(o.amount)}
                elif o.id in returns:
                    cut = cut_of[returns[o.id]]
                    sent: Mix = {}
                    for coin in cut.sent:
                        for g, v in mix.get(coin, {}).items():
                            sent[g] = sent.get(g, 0.0) + v
                    mix[o.id] = _scaled(sent, o.amount)
                else:
                    mix[o.id] = {UNKNOWN: float(o.amount)}
            continue
        pool: Mix = {}
        for coin in tx.inputs:
            for g, v in mix.get(coin, {}).items():
                pool[g] = pool.get(g, 0.0) + v
        for o in tx.outputs:
            if o.own:
                mix[o.id] = _scaled(pool, amounts[o.id])
    return mix


def held(wallet: Wallet, mix: Mapping[str, Mix]) -> Mix:
    """Sats of each group in the unspent coins."""
    out: Mix = {}
    for coin in wallet.unspent():
        for g, v in mix[coin].items():
            out[g] = out.get(g, 0.0) + v
    return out
