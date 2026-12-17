"""Properties of profile changes."""

from __future__ import annotations

from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from thegreycow.core.privacy.params import (
    BUILTIN_PROFILES,
    CUSTOM_RANGES,
    adjust,
    matching_builtin,
    profile_changes,
    reset,
)

BASES = st.sampled_from(list(BUILTIN_PROFILES.values()))
INTEGER = {"p_bit", "a_min", "min_blind_hops", "cooldown_blocks", "max_inputs"}
FIELD = st.sampled_from(
    sorted(set(CUSTOM_RANGES) - {"info_below_bits", "strong_from_bits"})
)


@st.composite
def change(draw: st.DrawFn) -> tuple[str, Any]:
    field = draw(FIELD)
    low, high = CUSTOM_RANGES[field]
    if field in INTEGER:
        return field, draw(st.integers(int(low), int(high)))
    return field, draw(st.floats(low, high, allow_nan=False))


@given(BASES, st.lists(change(), max_size=4))
def test_selected_button_iff_no_changes(
    base: Any, changes: list[tuple[str, Any]]
) -> None:
    prof = base
    for field, value in changes:
        prof = adjust(prof, {field: value})
    assert (matching_builtin(prof) is not None) == (profile_changes(prof) == {})
    if matching_builtin(prof) is not None:
        assert matching_builtin(prof) == prof.base


@given(BASES, st.lists(change(), min_size=1, max_size=4))
def test_reset_returns_to_the_base(base: Any, changes: list[tuple[str, Any]]) -> None:
    prof = base
    for field, value in changes:
        prof = adjust(prof, {field: value})
    back = reset(prof)
    assert back == BUILTIN_PROFILES[prof.base]
    assert matching_builtin(back) == prof.base


@given(BASES, change())
def test_a_real_change_is_remembered(base: Any, c: tuple[str, Any]) -> None:
    """Built-in profiles differ in several fields, so one change never
    lands on another one."""
    field, value = c
    prof = adjust(base, {field: value})
    assert getattr(prof, field) == value
    assert prof.base == base.name
    if value != getattr(base, field):
        assert profile_changes(prof) == {field: value}
        assert matching_builtin(prof) is None
