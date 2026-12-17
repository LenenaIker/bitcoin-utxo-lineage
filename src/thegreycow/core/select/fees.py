"""Mining fee and change cost of a spend.

Sizes are in weight units, as Bitcoin Core counts them, and the fee is
``ceil(feerate * vsize)``. The change follows Bitcoin Core's waste metric:
creating the change costs its output now plus spending it later at the
long-term feerate. When the excess over the payment and the fee does not
cover that cost, or the change would be dust, there is no change and the
excess goes to the miners.

``comision(S)`` of the design is ``FeePlan.fee`` (with the dropped excess when
there is no change) and ``coste_cambio(S)`` is ``FeePlan.change_cost``.

The change takes the script type of the payment when the wallet has a
descriptor of that type, so the change does not stand out from the payment
by its type. Otherwise it takes the most common type among the inputs
(``change_type``). Bitcoin Core matches the payment the same way, but falls
back to Taproot, then SegWit; TheGreyCow falls back to the inputs, which the
spend already reveals.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

DEFAULT_LONG_TERM_FEERATE = 10.0
"""sat/vB. Bitcoin Core's default ``-consolidatefeerate``."""


class ScriptType(StrEnum):
    """The output script types the fee estimates know."""

    P2WPKH = "p2wpkh"
    P2TR = "p2tr"
    P2WSH = "p2wsh"
    P2SH_P2WPKH = "p2sh-p2wpkh"
    P2PKH = "p2pkh"


# Weight of spending one input of each type: outpoint, sequence and script
# length (41 bytes * 4) plus the script sig or witness of a single-key spend.
INPUT_WEIGHT = {
    ScriptType.P2WPKH: 41 * 4 + 108,  # 68 vB, witness of a 72-byte signature
    ScriptType.P2TR: 41 * 4 + 66,  # 57.5 vB, key path
    ScriptType.P2SH_P2WPKH: 64 * 4 + 108,  # 91 vB
    ScriptType.P2PKH: 148 * 4,
}
OUTPUT_WEIGHT = {
    ScriptType.P2WPKH: 31 * 4,
    ScriptType.P2TR: 43 * 4,
    ScriptType.P2WSH: 43 * 4,
    ScriptType.P2SH_P2WPKH: 32 * 4,
    ScriptType.P2PKH: 34 * 4,
}
DUST = {
    ScriptType.P2WPKH: 294,
    ScriptType.P2TR: 330,
    ScriptType.P2WSH: 330,
    ScriptType.P2SH_P2WPKH: 540,
    ScriptType.P2PKH: 546,
}
TX_OVERHEAD = 10 * 4
"""Version, locktime and the input and output counts."""
SEGWIT_MARKER = 2


class FeeError(ValueError):
    pass


def script_type(address: str | None) -> ScriptType:
    """Script type of an address; unknown addresses count as P2WPKH."""
    if address is None:
        return ScriptType.P2WPKH
    lower = address.lower()
    m = re.match(r"^(bc|tb|bcrt)1([qp])", lower)
    if m:
        if m.group(2) == "p":
            return ScriptType.P2TR
        data = len(lower) - len(m.group(1)) - 1
        return ScriptType.P2WSH if data > 50 else ScriptType.P2WPKH
    if address[0] in "13mn":
        return ScriptType.P2PKH if address[0] in "1mn" else ScriptType.P2SH_P2WPKH
    if address[0] == "2":
        return ScriptType.P2SH_P2WPKH
    return ScriptType.P2WPKH


def vsize(weight: int) -> int:
    return math.ceil(weight / 4)


def fee_for(weight: int, feerate: float) -> int:
    """Mining fee in sats for ``weight`` at ``feerate`` sat/vB, rounded up."""
    return math.ceil(feerate * vsize(weight))


def tx_weight(inputs: Sequence[ScriptType], outputs: Sequence[ScriptType]) -> int:
    """Estimated weight of a transaction with these input and output script types, with
    the segwit marker when any input is segwit."""
    weight = TX_OVERHEAD + sum(INPUT_WEIGHT[t] for t in inputs)
    weight += sum(OUTPUT_WEIGHT[t] for t in outputs)
    if any(t is not ScriptType.P2PKH for t in inputs):
        weight += SEGWIT_MARKER
    return weight


@dataclass(frozen=True)
class FeePlan:
    """The fees of a spend: what goes to the miners now, the change, and what spending
    that change later will cost."""

    fee: int
    """Sats paid to miners now, including the excess when there is no change."""
    change: int
    """Value of the change output, 0 when there is none."""
    change_cost: int
    """Future cost of spending the change at the long-term feerate."""
    weight: int
    excess: int = 0
    """Sats over the payment and the fee given up to avoid a change."""
    change_type: ScriptType = ScriptType.P2WPKH
    """Script type the change was sized for (and must have, if any)."""

    @property
    def has_change(self) -> bool:
        return self.change > 0

    @property
    def vsize(self) -> int:
        return vsize(self.weight)

    @property
    def total(self) -> int:
        """Sats the selector adds to the privacy cost."""
        return self.fee + self.change_cost


def plan(
    input_amounts: Sequence[int],
    input_types: Sequence[ScriptType],
    amount: int,
    *,
    feerate: float,
    payment: ScriptType = ScriptType.P2WPKH,
    change: ScriptType = ScriptType.P2WPKH,
    long_term_feerate: float = DEFAULT_LONG_TERM_FEERATE,
) -> FeePlan:
    """Fee and change of paying ``amount`` with these inputs.

    Raises ``FeeError`` when the inputs do not cover the payment and the fee.
    """
    if len(input_amounts) != len(input_types) or not input_amounts:
        raise FeeError("one script type per input, and at least one input")
    if feerate < 0 or long_term_feerate < 0:
        raise FeeError("feerates must be non-negative")
    total = sum(input_amounts)
    w_plain = tx_weight(input_types, [payment])
    fee_plain = fee_for(w_plain, feerate)
    excess = total - amount - fee_plain
    if excess < 0:
        raise FeeError(
            f"inputs of {total} sats do not cover {amount} plus {fee_plain} in fees"
        )
    w_change = w_plain + OUTPUT_WEIGHT[change]
    fee_change = fee_for(w_change, feerate)
    change_value = total - amount - fee_change
    spend_later = math.ceil(long_term_feerate * vsize(INPUT_WEIGHT[_spendable(change)]))
    cost_of_change = (fee_change - fee_plain) + spend_later
    if change_value >= DUST[change] and excess > cost_of_change:
        return FeePlan(
            fee=fee_change,
            change=change_value,
            change_cost=spend_later,
            weight=w_change,
            change_type=change,
        )
    return FeePlan(
        fee=fee_plain + excess,
        change=0,
        change_cost=0,
        weight=w_plain,
        excess=excess,
        change_type=change,
    )


def descriptor_type(descriptor: str) -> ScriptType:
    """Script type of the addresses of a single-key output descriptor."""
    text = descriptor.strip().lower()
    for prefix, kind in (
        ("tr(", ScriptType.P2TR),
        ("wpkh(", ScriptType.P2WPKH),
        ("sh(wpkh(", ScriptType.P2SH_P2WPKH),
        ("pkh(", ScriptType.P2PKH),
        ("wsh(", ScriptType.P2WSH),
    ):
        if text.startswith(prefix):
            return kind
    return ScriptType.P2WPKH


def change_type(
    payment: ScriptType,
    available: Sequence[ScriptType],
    inputs: Sequence[ScriptType],
) -> ScriptType:
    """Script type of the change of a spend.

    ``available`` are the types of the wallet's descriptors, in their order.
    The payment's type when the wallet has it; otherwise the most common
    input type the wallet has, ties going to the earlier descriptor; and
    the first descriptor's type when nothing else applies.
    """
    if not available:
        raise FeeError("the wallet has no descriptor for the change")
    if payment in available:
        return payment
    counts = {kind: sum(1 for i in inputs if i == kind) for kind in available}
    best = max(available, key=lambda kind: counts[kind])  # first maximum wins
    return best if counts[best] else available[0]


def _spendable(kind: ScriptType) -> ScriptType:
    """The change is ours, so it is a single-key type we know how to spend."""
    return kind if kind in INPUT_WEIGHT else ScriptType.P2WPKH
