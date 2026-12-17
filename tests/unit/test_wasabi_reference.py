"""The internal Wasabi reference against the regtest snapshots.

``AnonsetEngine.wasabi_anonset`` ports one pass of Wasabi's
BlockchainAnalyzer. A running Wasabi wallet analyzes its own transactions
twice, when they enter the mempool and again when they confirm, and the
second pass starts from the inputs the first one rewrote
(``AdjustWalletInputs``, ``AnalyzeSelfSpendWalletInputs``). ``LiveWasabi``
emulates that second pass, only here, to measure it: whether the core should
follow it is a separate open question.

The wallet is the one observed in validation
(tests/fixtures/regtest-observed.yaml) and the scores are those of
regtest/results/results.json.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from thegreycow.core.model.domain import (
    Founder,
    FounderClass,
    Output,
    RoundInfo,
    Tx,
    TxType,
)
from thegreycow.core.model.domain import Wallet as DomainWallet
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.anonset import (
    AnonsetEngine,
    _Composition,
    _Frozen,
    _own_count,
    _weighted_average,
    intersect,
)
from thegreycow.core.privacy.params import BUILTIN_PROFILES
from thegreycow.wallet_file import load

ROOT = Path(__file__).parent.parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "regtest-observed.yaml"
RESULTS = ROOT / "regtest" / "results" / "results.json"
TOLERANCE = 0.01

ROUND_2 = "649b094f3ad09617c01b1573f9e2524b0a871d361f958104b5de30fb97c70268"
SPENT_BEFORE_SECOND_PASS = f"{ROUND_2}:1"
"""Spent in round 3 (block 238) while round 2 had only had its first pass, so
its last unspent score (block 237) is the single-pass one."""


class LiveWasabi(AnonsetEngine):
    """The Wasabi reference after both passes."""

    def _compute(self, coin: str, comp: _Composition, overrides: _Frozen) -> float:
        if comp is not self._wasabi:
            return super()._compute(coin, comp, overrides)
        g = self.graph
        tx = g.created_by(coin)
        if tx.type is TxType.RECEIVE:
            return 1.0
        values = [self._anonset(x, comp, overrides) for x in tx.inputs]
        if tx.type is TxType.NORMAL:
            if g.is_payment_change(coin):
                return 1.0
            first = intersect(values)
            second = intersect([first] * len(values))
            return intersect([second, first])
        penalties = [self._penalty(x, tx, 1, comp) for x in tx.inputs]
        start, outputs = self._round(tx, values, penalties)
        smallest = min(outputs.values())
        if smallest < start:
            values = [smallest] * len(values)
            _, outputs = self._round(tx, values, penalties)
        return outputs[coin]

    def _round(
        self, tx: Tx, values: Sequence[float], penalties: Sequence[float]
    ) -> tuple[float, dict[str, float]]:
        """One pass over a coinjoin (rounds under 21 inputs: not IsWasabi2Cj,
        so an output with no foreign equal output starts from the minimum)."""
        g = self.graph
        assert tx.round is not None
        amounts = [g.output(x).amount for x in tx.inputs]
        start = _weighted_average(list(zip(values, amounts, strict=True)))
        start_s = _weighted_average(
            [(v - p, a) for v, p, a in zip(values, penalties, amounts, strict=True)]
        )
        scores = {}
        for out in tx.outputs:
            if not out.own:
                continue
            foreign = tx.round.k.get(out.amount, 0) - _own_count(tx, out.amount)
            if g.is_blind_output(out.id) and foreign > 0:
                gain = self.round_gain(tx, out.amount, 0.0)
                scores[out.id] = max(start_s + gain, gain + 1, start)
            else:
                scores[out.id] = min(values)
        return start, scores


def close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE * b + 1e-9


@pytest.fixture(scope="module")
def results() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(RESULTS.read_text(encoding="utf-8"))
    return data


@pytest.fixture(scope="module")
def wallet() -> DomainWallet:
    return load(FIXTURE).wallet


@pytest.mark.parametrize("profile", ["standard", "strict"])
def test_two_passes_match_every_unspent_score(
    wallet: DomainWallet, results: dict[str, Any], profile: str
) -> None:
    live = LiveWasabi(AncestryGraph(wallet), BUILTIN_PROFILES[profile])
    off = {
        r["coin"]: (r["wasabi"], live.wasabi_anonset(r["coin"]))
        for r in results[profile]["coins"]
        if not close(live.wasabi_anonset(r["coin"]), r["wasabi"])
    }
    assert set(off) == {SPENT_BEFORE_SECOND_PASS}, off
    assert len(results[profile]["coins"]) == 34


def test_one_pass_is_what_wasabi_shows_before_the_second(
    wallet: DomainWallet, results: dict[str, Any]
) -> None:
    """Block 237: round 2 has had only its first pass, which is what the core
    reference computes; from block 238 on, Wasabi shows the second."""
    profile = BUILTIN_PROFILES["standard"]
    single = AnonsetEngine(AncestryGraph(wallet), profile)
    live = LiveWasabi(AncestryGraph(wallet), profile)
    first, later = results["snapshots"]["block_237"], results["snapshots"]["final"]
    coins = [c for c in first if c.startswith(ROUND_2)]
    assert len(coins) == 6
    for coin in coins:
        assert close(single.wasabi_anonset(coin), first[coin]), coin
    # Unspent at the end: a later round's AdjustWalletInputs rewrote the rest.
    unspent = [c for c in coins if c not in wallet.spent_by()]
    assert len(unspent) == 4
    for coin in unspent:
        assert close(live.wasabi_anonset(coin), later[coin]), coin
        assert not close(single.wasabi_anonset(coin), later[coin]) or (
            later[coin] == 1.0
        )


def test_two_passes_halve_a_one_coin_self_spend() -> None:
    """The case that breaks A(TheGreyCow) <= A(Wasabi) against the live
    score (found by test_invariants): a mixed coin sent to ourselves. It
    follows from the code path of the regtest consolidation, which matches;
    a one-coin self-spend was not part of the regtest run."""
    wallet = DomainWallet(
        founders={"F": Founder("F", FounderClass.KYC)},
        transactions=(
            Tx("d", TxType.RECEIVE, (), (Output("d1", 300_000, True, founder="F"),)),
            Tx(
                "cj",
                TxType.COINJOIN,
                ("d1",),
                (Output("m", 100_000, True), Output("f", 100_000, False)),
                round=RoundInfo(k={100_000: 2}, foreign_inputs=1),
            ),
            Tx("self", TxType.NORMAL, ("m",), (Output("s", 99_000, True),)),
        ),
    )
    profile = BUILTIN_PROFILES["standard"]
    single = AnonsetEngine(AncestryGraph(wallet), profile)
    live = LiveWasabi(AncestryGraph(wallet), profile)
    assert single.wasabi_anonset("m") == live.wasabi_anonset("m") == 2.0
    assert single.wasabi_anonset("s") == 2.0
    assert live.wasabi_anonset("s") == 1.0
    assert single.anonset("s") > live.wasabi_anonset("s")


RESULTS_V1 = ROOT / "regtest" / "results-v1.0" / "results.json"
"""The v1.0 run (plan step 1): a self-spend and a restore from the mnemonic."""


@pytest.fixture(scope="module")
def results_v1() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(RESULTS_V1.read_text(encoding="utf-8"))
    return data


def test_regtest_self_spend_is_halved_once_confirmed(
    results_v1: dict[str, Any],
) -> None:
    """Measured: the first pass (mempool) keeps the score, the second pass
    (confirmation) halves it, as test_two_passes_halve_a_one_coin_self_spend
    predicts from the code."""
    spend = results_v1["self_spend"]
    assert spend["input_score"] >= 2
    assert close(spend["mempool_score"], spend["input_score"])
    assert close(spend["confirmed_score"], spend["input_score"] / 2)
    assert close(spend["confirmed_score"], spend["predicted_second_pass"])


def test_regtest_restored_wallet_shows_the_one_pass_reference(
    results_v1: dict[str, Any],
) -> None:
    """Measured: a wallet restored from its mnemonic, on a daemon with no
    other wallet, shows the core's one-pass reference on every unspent coin,
    and TheGreyCow stays at or below it on every observer."""
    restored = results_v1["restored"]
    assert restored["missing"] == []
    unspent = [r for r in restored["rows"] if not r["spent"]]
    assert len(unspent) == restored["unspent"] > 0
    for row in unspent:
        assert close(row["restored"], row["reference"]), row["coin"]
    by_coin = {r["coin"]: r for r in unspent}
    for profile in ("standard", "strict"):
        for row in results_v1[profile]["coins"]:
            if row["coin"] in by_coin:
                restored_score = by_coin[row["coin"]]["restored"]
                assert row["worst"] <= restored_score * (1 + TOLERANCE) + 1e-9
