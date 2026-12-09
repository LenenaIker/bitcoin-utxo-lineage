"""A kruw.io-like coordinator: standard denominations, a greedy split of the
wallet's inputs and the other participants reduced to k per denomination.

Simpler than the real one: no failed or blame rounds, no late coins, no
hidden coordinator tip, no random output selection (Sake), and the remixes
by the same participants (``foreign_from``) are not modelled.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass

from tgcsim.scenario import Scenario
from thegreycow.core import Output, RoundInfo, Tx, TxType, Wallet

INPUT_VBYTES = 58
"""P2TR key-path input (57.5 vB), the script type Wasabi 2.x registers."""
OUTPUT_VBYTES = 43
TX_OVERHEAD_VBYTES = 11
MAX_DENOMINATION = 4_300_000_000_000


def standard_denominations(minimum: int, maximum: int = MAX_DENOMINATION) -> list[int]:
    """Wasabi 2.8.5 ``DenominationBuilder.CreateDenominationAmounts``: powers
    of 2 and 3, twice the powers of 3, and 1, 2 and 5 times the powers of 10,
    between the minimum and the maximum output. Largest first."""
    values: set[int] = set()
    for times, base in ((1, 2), (1, 3), (2, 3), (1, 10), (2, 10), (5, 10)):
        v = times
        while v <= maximum:
            if v >= minimum:
                values.add(v)
            v *= base
    return sorted(values, reverse=True)


def round_fee(inputs: int, outputs: int, feerate: float) -> int:
    """The wallet's share of the mining fee (Wasabi splits it by the inputs
    and outputs each wallet registers). Coordination fee: 0 at kruw.io."""
    return round(feerate * (INPUT_VBYTES * inputs + OUTPUT_VBYTES * outputs))


def spend_fee(inputs: int, outputs: int, feerate: float) -> int:
    """Fee of a normal transaction, the same rule for both policies."""
    vbytes = TX_OVERHEAD_VBYTES + INPUT_VBYTES * inputs + OUTPUT_VBYTES * outputs
    return round(feerate * vbytes)


@dataclass(frozen=True)
class Split:
    equal: tuple[int, ...]
    """Own equal outputs, largest first."""
    change: int
    """Non-standard output; 0 when the leftover goes to the miners."""
    fee: int
    """Mining fee, including any leftover given up."""


def decompose(total: int, inputs: int, sc: Scenario, denoms: Sequence[int]) -> Split:
    """Greedy split of ``total`` into standard denominations, at most
    ``sc.max_outputs`` of them. What is left becomes a change output when it
    is worth one, else it goes to the miners."""
    equal: list[int] = []
    left = total
    for d in denoms:
        while len(equal) < sc.max_outputs:
            fee = round_fee(inputs, len(equal) + 1, sc.feerate)
            if left - d - fee < 0:
                break
            equal.append(d)
            left -= d
        if len(equal) >= sc.max_outputs:
            break
    fee_change = round_fee(inputs, len(equal) + 1, sc.feerate)
    change = left - fee_change
    if equal and change >= sc.min_output and change not in equal:
        return Split(tuple(equal), change, fee_change)
    return Split(tuple(equal), 0, total - sum(equal))


def draw_k(rng: random.Random, sc: Scenario, own: int) -> int:
    """Equal outputs of one denomination in the round, ours included."""
    k = sc.k_min + sum(rng.random() < sc.k_p for _ in range(sc.k_extra))
    return k if k > own else own + sc.k_min


def input_target(rng: random.Random, sc: Scenario) -> int:
    """How many coins the wallet tries to register in a round."""
    extra = sum(rng.random() < sc.input_target_p for _ in range(sc.max_inputs - 1))
    return 1 + extra


def make_round(
    wallet: Wallet,
    tx_id: str,
    inputs: Sequence[str],
    rng: random.Random,
    sc: Scenario,
    denoms: Sequence[int],
) -> Tx | None:
    """The coinjoin of ``inputs``, or None when they make no equal output."""
    outputs = wallet.outputs()
    total = sum(outputs[c][1].amount for c in inputs)
    split = decompose(total, len(inputs), sc, denoms)
    if not split.equal:
        return None
    outs: list[Output] = []
    k: dict[int, int] = {}
    for i, amount in enumerate(split.equal):
        outs.append(Output(f"{tx_id}:{i}", amount, True, vout=i))
    for amount in sorted(set(split.equal), reverse=True):
        k[amount] = draw_k(rng, sc, split.equal.count(amount))
    if split.change:
        n = len(outs)
        outs.append(Output(f"{tx_id}:{n}", split.change, True, vout=n))
    low, high = sc.foreign_inputs
    info = RoundInfo(k=k, foreign_inputs=rng.randint(low, high), coordinator="kruw")
    return Tx(tx_id, TxType.COINJOIN, tuple(inputs), tuple(outs), round=info)


def mixable(amount: int, sc: Scenario) -> bool:
    """A coin that can make at least one standard output on its own."""
    return amount - round_fee(1, 1, sc.feerate) >= sc.min_output
