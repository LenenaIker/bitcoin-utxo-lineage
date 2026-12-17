from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from scenario_loader import SCENARIO_DIR, load_scenario

from thegreycow.core.privacy.evaluate import Report, evaluate_coinjoin, evaluate_spend
from thegreycow.core.privacy.params import STANDARD, STRICT
from thegreycow.core.privacy.verdict import Verdict, severity_from_bits
from thegreycow.core.rules.findings import Immature
from thegreycow.wallet_file import WalletFile, parse


def wf(name: str) -> WalletFile:
    return load_scenario(SCENARIO_DIR / f"{name}.yaml").wallet_file


def spend(name: str, coins: list[str], profile: str = "standard", **kw: Any) -> Report:
    w = wf(name)
    return evaluate_spend(w.wallet, coins, w.profiles[profile], **kw)


@pytest.mark.parametrize(
    ("bits", "verdict"),
    [
        (0.0, Verdict.PERMIT),
        (0.5, Verdict.INFO),
        (1.0, Verdict.WARNING),
        (2.99, Verdict.WARNING),
        (3.0, Verdict.STRONG_WARNING),
    ],
)
def test_severity_from_bits(bits: float, verdict: Verdict) -> None:
    assert severity_from_bits(bits) is verdict


def test_r2_and_r8_are_told_apart() -> None:
    assert spend("E02", ["m1", "c1"]).rules == {"R2"}
    assert spend("E19", ["m1", "u2"]).rules == {"R2"}
    assert spend("E05", ["m1", "m2"]).rules == {"R8"}


def test_r1_permissive_reports_r1_as_strong_warning() -> None:
    report = spend("E04b", ["k2m", "f2m"], "custom")
    (finding,) = [f for f in report.findings if f.rule == "R1"]
    assert finding.verdict is Verdict.STRONG_WARNING
    assert report.bits < 3  # the strong warning comes from the rule, not the bits


def test_r3_can_be_disabled_in_custom_profile() -> None:
    w = wf("E15")
    custom = replace(STANDARD, name="custom", r3_enabled=False)
    assert evaluate_spend(w.wallet, ["small"], STANDARD).rules == {"R3"}
    assert evaluate_spend(w.wallet, ["small"], custom).verdict is Verdict.PERMIT


def test_r3_reports_rounds_left() -> None:
    report = spend("E20", ["a3"])
    (finding,) = report.findings
    assert isinstance(finding.data, Immature)
    assert finding.data.rounds_left == 1


def test_r9_adds_its_fixed_bit_in_strict() -> None:
    data = {
        "founders": [{"id": "F1", "class": "F2F-anon"}],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [{"id": "u", "amount": 300000, "founder": "F1"}],
            },
            *[
                {
                    "id": f"cj{i}",
                    "type": "coinjoin",
                    "height": 100 + i,
                    "k": {100000: 100},
                    "foreign_inputs": 98,
                    "inputs": [prev],
                    "outputs": [{"id": f"m{i}", "amount": 100000}],
                }
                for i, prev in ((1, "u"), (2, "m1"), (3, "m2"))
            ],
        ],
    }
    w = parse(data)
    report = evaluate_spend(w.wallet, ["m3"], STRICT, height=110)
    assert report.rules == {"R9"}
    assert report.bits == 1.0


def test_r7_only_for_post_mix_change() -> None:
    data = {
        "founders": [
            {"id": "F1", "class": "F2F-anon"},
            {"id": "pay:payee", "class": "F2F-anon"},  # declared: no R0
        ],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [{"id": "u", "amount": 300000, "founder": "F1"}],
            },
            {
                "id": "pay",
                "type": "normal",
                "inputs": ["u"],
                "outputs": [
                    {"id": "shop", "amount": 100000, "own": False},
                    {"id": "ch", "amount": 199000},
                ],
            },
        ],
    }
    w = parse(data)
    assert evaluate_spend(w.wallet, ["ch"], STANDARD).rules == frozenset()


def test_r7_alone_is_informative() -> None:
    report = spend("E06", ["ch1"])
    assert report.rules == {"R7"}
    assert report.verdict is Verdict.INFO


def test_r5_not_raised_across_groups() -> None:
    report = spend("E04b", ["k2m", "f2m"], "custom")
    assert "R5" not in report.rules


def test_coinjoin_recommendations() -> None:
    w = wf("E07")
    std = w.profiles["standard"]
    assert evaluate_coinjoin(w.wallet, ["m1", "m2"], std).verdict is Verdict.PERMIT
    rec = evaluate_coinjoin(w.wallet, ["k2m", "f2m"], std)
    assert rec.verdict is Verdict.RECOMMENDATION
    assert rec.rules == {"R1"}

    e18 = wf("E18")
    rec = evaluate_coinjoin(e18.wallet, ["u1"], STANDARD)
    assert rec.rules == {"R0"}

    e02 = wf("E02")
    rec = evaluate_coinjoin(e02.wallet, ["m1", "c1"], STANDARD)
    assert rec.rules == {"R2"}


def test_spend_rejects_spent_or_unknown_coins() -> None:
    w = wf("E05")
    with pytest.raises(ValueError, match="not unspent"):
        evaluate_spend(w.wallet, ["u1"], STANDARD)
    with pytest.raises(ValueError, match="no coins"):
        evaluate_spend(w.wallet, [], STANDARD)


def test_findings_are_sorted_by_severity() -> None:
    report = spend("E02", ["m1", "c1"], "strict")
    verdicts = [f.verdict for f in report.findings]
    assert verdicts == sorted(verdicts, reverse=True)
    assert {"R2", "R3"} <= report.rules


def test_a_given_engine_must_match_the_wallet_and_profile() -> None:
    """The rules read ``profile`` and the anonsets read the engine's, so a
    mismatch is an error, not a mix."""
    from thegreycow.core.model.genome import genome
    from thegreycow.core.privacy.anonset import AnonsetEngine

    w = wf("E02").wallet
    engine = AnonsetEngine.for_wallet(w, STANDARD)
    assert evaluate_spend(w, ["m1"], STANDARD, engine=engine).verdict is not None
    with pytest.raises(ValueError, match="profile 'standard', not 'strict'"):
        evaluate_spend(w, ["m1"], STRICT, engine=engine)
    with pytest.raises(ValueError, match="another wallet"):
        evaluate_coinjoin(wf("E05").wallet, ["m1"], STANDARD, engine=engine)
    with pytest.raises(ValueError, match="profile"):
        genome(w, "m1", STRICT, engine=engine)
    # An equal wallet (another object with the same content) is fine.
    assert genome(wf("E02").wallet, "m1", STANDARD, engine=engine).coin == "m1"
