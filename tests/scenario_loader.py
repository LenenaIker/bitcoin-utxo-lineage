"""The scenario fixtures in tests/scenarios (loader in thegreycow.examples)."""

from __future__ import annotations

from pathlib import Path

from thegreycow.examples import (
    EXPECTED_KEYS,
    VERDICTS,
    Case,
    CaseKind,
    Scenario,
    load_scenario,
)
from thegreycow.examples import load_all as _load_all

SCENARIO_DIR = Path(__file__).parent / "scenarios"

__all__ = [
    "EXPECTED_KEYS",
    "SCENARIO_DIR",
    "VERDICTS",
    "Case",
    "CaseKind",
    "Scenario",
    "load_all",
    "load_scenario",
]


def load_all() -> list[Scenario]:
    return _load_all(SCENARIO_DIR)
