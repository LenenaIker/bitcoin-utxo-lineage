"""The scenarios (tests/scenarios).

Every case runs once per profile listed in its ``expected`` block.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import pytest
from scenario_loader import Case, CaseKind, Scenario, load_all

from thegreycow.core.model.genome import Genome, genome
from thegreycow.core.privacy.evaluate import Report, evaluate_coinjoin, evaluate_spend

REL_TOL = 0.01
ABS_TOL = 0.01  # for values expected to be zero


def _params() -> list[Any]:
    return [
        pytest.param(scenario, case, profile, id=f"{scenario.id}-{case.name}-{profile}")
        for scenario in load_all()
        for case in scenario.cases
        for profile in case.expected
    ]


@pytest.mark.parametrize(("scenario", "case", "profile_name"), _params())
def test_scenario(scenario: Scenario, case: Case, profile_name: str) -> None:
    wallet = scenario.wallet_file.wallet
    profile = scenario.wallet_file.profiles[profile_name]
    expected = case.expected[profile_name]

    if case.kind is CaseKind.GENOME:
        check_genome(genome(wallet, case.coins[0], profile), expected)
    elif case.kind is CaseKind.COINJOIN:
        check_report(evaluate_coinjoin(wallet, case.coins, profile), expected)
    else:
        report = evaluate_spend(
            wallet,
            case.coins,
            profile,
            height=case.height,
            destination=case.destination,
        )
        check_report(report, expected)


def close(actual: float, expected: float) -> bool:
    return math.isclose(actual, expected, rel_tol=REL_TOL, abs_tol=ABS_TOL)


def check_report(report: Report, expected: Mapping[str, Any]) -> None:
    if "verdict" in expected:
        assert report.verdict.name.lower() == expected["verdict"], report
    for rule in expected.get("rules", []):
        assert rule in report.rules, f"missing {rule} in {sorted(report.rules)}"
    for rule in expected.get("absent_rules", []):
        assert rule not in report.rules, f"unexpected {rule}"
    if "bits" in expected:
        assert close(report.bits, expected["bits"]), (report.bits, expected["bits"])
    if "sats" in expected:
        assert close(report.sats, expected["sats"]), (report.sats, expected["sats"])
    if "explanation" in expected:
        text = " ".join(report.explanations)
        assert expected["explanation"] in text, text


def check_genome(g: Genome, expected: Mapping[str, Any]) -> None:
    for observer, value in expected.get("anonset", {}).items():
        assert close(g.anonset[observer], value), (observer, g.anonset, value)
    if "wasabi_anonset" in expected:
        assert close(g.wasabi_anonset, expected["wasabi_anonset"])
    if "blind_hops" in expected:
        assert g.blind_hops == expected["blind_hops"]
    if "toxic" in expected:
        assert g.toxic is expected["toxic"]
    if "rounds_left" in expected:
        assert g.rounds_left == expected["rounds_left"], g.rounds_left
    if "remix_cost_warning" in expected:
        assert g.remix_cost_warning is expected["remix_cost_warning"]
    if "group" in expected:
        assert g.group is not None, g
        assert g.group.name.lower() == expected["group"], g.group
    if "founders" in expected:
        assert sorted(g.founders) == sorted(expected["founders"]), g.founders
    if "explanation" in expected:
        text = " ".join(g.explanations)
        assert expected["explanation"] in text, text
