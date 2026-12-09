"""The fixed analyst of measure 2: what a chain analyst links with public
rules only, written before measuring and not tuned to either policy.

Clusters of coins it believes have one owner:

1. **Common inputs:** the inputs of a transaction that is not a coinjoin,
   with the output of a transaction that has only own outputs.
2. **Change of a payment**, only when a public rule finds it:
   - *script type:* the only output of the type every input has;
   - *round amount:* when only one output is round, the other is the change.
   A rule that points at the payment links nothing of the wallet.
3. **Exposed participant of a round:** when every own output of a round (its
   change included) ends in one cluster, the analyst adds their sum and
   matches it to the wallet's inputs of that round. Repeated until nothing
   changes. Nothing else of a round is linked: the change of a round is not
   tied to its inputs, because with arbitrary amounts and hundreds of
   inputs that is not unambiguous (Gavenda et al., ESORICS 2025).

Identity: a deposit from the exchange with KYC, and the inputs of a payment
to it, name their cluster.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from tgcsim.analyst import _Union
from tgcsim.behavior import Destination
from thegreycow.core import FounderClass, Tx, TxType, Wallet

DEPOSIT_SCRIPT = "p2wpkh"
"""Wasabi 2.x receives on SegWit v0 by default; the exchange and the cut's
returns pay there."""
ROUND_SCRIPT = "p2tr"
"""Outputs of a Wasabi 2.x round, the type it registers."""
SELF_SCRIPT = "p2tr"
"""A transaction with only own outputs (consolidation): Wasabi's internal
key, Taproot most of the time. No rule reads it, but its spends do."""

ROUND_UNIT = 100_000
"""A payment amount is round when it is a multiple of this (0.001 BTC)."""


def is_round(amount: int) -> bool:
    return amount % ROUND_UNIT == 0


@dataclass(frozen=True)
class View:
    cluster: Mapping[str, str]
    """Own coin -> its cluster."""
    named: frozenset[str]
    """Clusters the analyst can put a name to."""
    changes_found: int
    payments_with_change: int

    def identified(self, coin: str) -> bool:
        return self.cluster[coin] in self.named


def script_of(wallet: Wallet, scripts: Mapping[str, tuple[str, str]]) -> dict[str, str]:
    """Own coin -> script type, as the chain shows it."""
    out: dict[str, str] = {}
    for tx in wallet.transactions:
        for o in tx.outputs:
            if not o.own:
                continue
            if tx.type is TxType.RECEIVE:
                out[o.id] = DEPOSIT_SCRIPT
            elif tx.type is TxType.COINJOIN:
                out[o.id] = ROUND_SCRIPT
            elif tx.id in scripts:
                out[o.id] = scripts[tx.id][1]
            else:
                out[o.id] = SELF_SCRIPT
    return out


def found_change(
    tx: Tx,
    in_scripts: list[str],
    pay_script: str,
    change_script: str,
    round_amount: Callable[[int], bool] = is_round,
) -> bool:
    """Whether a public rule points at the own output of a payment with two
    outputs, one of them ours."""
    payment = next(o for o in tx.outputs if not o.own)
    change = next(o for o in tx.outputs if o.own)
    if len(set(in_scripts)) == 1:
        kind = in_scripts[0]
        matches = [s == kind for s in (pay_script, change_script)]
        if sum(matches) == 1:
            return matches[1]
    rounds = [round_amount(payment.amount), round_amount(change.amount)]
    if sum(rounds) == 1:
        return rounds[0]
    return False


def view(
    wallet: Wallet,
    scripts: Mapping[str, tuple[str, str]],
    round_amount: Callable[[int], bool] = is_round,
) -> View:
    """``scripts``: payment tx -> (payment script, change script)."""
    uf = _Union()
    named: set[str] = set()
    types = script_of(wallet, scripts)
    rounds: list[Tx] = []
    changes = payments = 0
    for tx in wallet.transactions:
        own = [o.id for o in tx.outputs if o.own]
        for coin in own:
            uf.find(coin)
        if tx.type is TxType.RECEIVE:
            for o in tx.outputs:
                if (
                    o.own
                    and o.founder is not None
                    and wallet.founders[o.founder].cls is FounderClass.KYC
                ):
                    named.add(o.id)
            continue
        if tx.type is TxType.COINJOIN:
            rounds.append(tx)
            continue
        uf.union(list(tx.inputs))
        foreign = [o for o in tx.outputs if not o.own]
        if not foreign:
            uf.union([*tx.inputs, *own])
        elif len(tx.outputs) == 2 and len(own) == 1 and tx.id in scripts:
            payments += 1
            pay_script, change_script = scripts[tx.id]
            in_scripts = [types[c] for c in tx.inputs]
            if found_change(tx, in_scripts, pay_script, change_script, round_amount):
                changes += 1
                uf.union([tx.inputs[0], own[0]])
        if any(o.address == Destination.KYC.value for o in foreign):
            named.add(tx.inputs[0])

    # Exposed participants, until nothing changes.
    changed = True
    while changed:
        changed = False
        for tx in rounds:
            own = [o.id for o in tx.outputs if o.own]
            if len(own) < 2 or len({uf.find(c) for c in own}) != 1:
                continue
            before = {uf.find(c) for c in (*tx.inputs, own[0])}
            if len(before) > 1:
                uf.union([own[0], *tx.inputs])
                changed = True

    coins = [o.id for tx in wallet.transactions for o in tx.outputs if o.own]
    cluster = {c: uf.find(c) for c in coins}
    return View(
        cluster=cluster,
        named=frozenset(uf.find(c) for c in named),
        changes_found=changes,
        payments_with_change=payments,
    )
