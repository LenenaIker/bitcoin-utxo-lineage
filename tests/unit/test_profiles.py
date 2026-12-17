"""Built-in profiles, changes on top of them and the selected button."""

from __future__ import annotations

from dataclasses import replace

import pytest
import yaml
from scenario_loader import SCENARIO_DIR, load_scenario

from thegreycow.core.privacy.evaluate import evaluate_spend
from thegreycow.core.privacy.params import (
    BUILTIN_PROFILES,
    ECONOMY,
    PREFERENCES,
    STANDARD,
    STRICT,
    adjust,
    custom_profile,
    matching_builtin,
    profile_changes,
    reset,
)
from thegreycow.core.privacy.verdict import Verdict, severity_from_bits
from thegreycow.wallet_file import dumps, parse


def test_three_builtin_profiles_from_most_to_least_private() -> None:
    assert list(BUILTIN_PROFILES) == ["strict", "standard", "economy"]
    assert STRICT.a_min > STANDARD.a_min > ECONOMY.a_min
    assert STRICT.p_bit > STANDARD.p_bit > ECONOMY.p_bit
    assert STRICT.max_inputs < STANDARD.max_inputs <= ECONOMY.max_inputs


def test_no_builtin_profile_relaxes_r1() -> None:
    for prof in BUILTIN_PROFILES.values():
        assert not prof.r1_permissive
        assert prof.r1_max_p == pytest.approx(1 / 100)


def test_builtin_profiles_start_from_themselves() -> None:
    for name, prof in BUILTIN_PROFILES.items():
        assert prof.base == name
        assert profile_changes(prof) == {}
        assert matching_builtin(prof) == name


def test_a_change_unselects_the_button_and_reset_selects_it_again() -> None:
    mine = adjust(STANDARD, {"a_min": 10})
    assert mine.base == "standard"
    assert profile_changes(mine) == {"a_min": 10}
    assert matching_builtin(mine) is None
    back = reset(mine)
    assert matching_builtin(back) == "standard"
    assert profile_changes(back) == {}


def test_changes_accumulate_and_undoing_one_removes_it() -> None:
    mine = adjust(adjust(STANDARD, {"a_min": 10}), {"max_inputs": 6})
    assert profile_changes(mine) == {"a_min": 10, "max_inputs": 6}
    mine = adjust(mine, {"a_min": STANDARD.a_min})
    assert profile_changes(mine) == {"max_inputs": 6}


def test_reaching_another_builtin_moves_the_base_to_it() -> None:
    values = {
        f: getattr(ECONOMY, f)
        for f in PREFERENCES
        if getattr(ECONOMY, f) != getattr(STANDARD, f)
    }
    mine = adjust(STANDARD, values)
    assert mine.base == "economy"
    assert matching_builtin(mine) == "economy"
    assert profile_changes(mine) == {}


def test_adjust_keeps_the_name() -> None:
    active = replace(STANDARD, name="active")
    assert adjust(active, {"a_min": 10}).name == "active"
    assert reset(adjust(active, {"a_min": 10})).name == "active"


@pytest.mark.parametrize(
    "changes",
    [
        {"a_min": 4},
        {"max_inputs": 21},
        {"r1_max_p": 1 / 5},
        {"r1_max_p": 1 / 100_000},
        {"info_below_bits": 4.0},
        {"name": "x"},
        {"base": "strict"},
        {"unknown": 1},
    ],
)
def test_out_of_range_or_unknown_changes_are_refused(
    changes: dict[str, object],
) -> None:
    with pytest.raises(ValueError):
        adjust(STANDARD, changes)


def test_warning_thresholds_come_from_the_profile() -> None:
    assert severity_from_bits(2.0, 1.0, 3.0) is Verdict.WARNING
    assert severity_from_bits(2.0, 2.5, 3.0) is Verdict.INFO
    assert severity_from_bits(2.0, 0.5, 1.5) is Verdict.STRONG_WARNING


def test_r1_threshold_comes_from_the_profile() -> None:
    w = load_scenario(SCENARIO_DIR / "E04b.yaml").wallet_file
    loose = w.profiles["custom"]
    tight = adjust(loose, {"r1_max_p": 1 / 10_000})
    verdict = {
        p.r1_max_p: next(
            f.verdict
            for f in evaluate_spend(w.wallet, ["k2m", "f2m"], p).findings
            if f.rule == "R1"
        )
        for p in (loose, tight)
    }
    assert verdict[loose.r1_max_p] is Verdict.STRONG_WARNING
    assert verdict[tight.r1_max_p] is Verdict.BLOCK


def test_wallet_file_keeps_the_base_and_only_the_changes() -> None:
    w = load_scenario(SCENARIO_DIR / "E04b.yaml").wallet_file
    custom = custom_profile("mine", STRICT, {"a_min": 40})
    text = dumps(replace(w, profiles={**w.profiles, "mine": custom}))
    again = parse(yaml.safe_load(text))
    assert again.profiles["mine"] == custom
    assert "base: strict" in text
