"""Properties of the mixing table over every spend of the scenarios."""

from __future__ import annotations

import math

import pytest
from scenario_loader import CaseKind, load_all

from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.anonset import AnonsetEngine
from thegreycow.core.privacy.cost import privacy_cost
from thegreycow.core.privacy.evaluate import evaluate_spend
from thegreycow.core.privacy.params import (
    BUILTIN_PROFILES,
    MIX_FIELDS,
    MixTreatment,
    Profile,
    adjust,
)

SPENDS = [
    pytest.param(s, c, id=f"{s.id}-{c.name}")
    for s in load_all()
    for c in s.cases
    if c.kind is CaseKind.SPEND
]


def at_cost(profile: Profile) -> Profile:
    """The same profile with every settable pair at the model's cost."""
    return adjust(profile, dict.fromkeys(MIX_FIELDS, MixTreatment.COST))


def blocked(profile: Profile) -> Profile:
    return adjust(profile, dict.fromkeys(MIX_FIELDS, MixTreatment.BLOCK))


@pytest.mark.parametrize(("scenario", "case"), SPENDS)
def test_free_never_costs_more_and_the_loss_does_not_move(scenario, case) -> None:  # type: ignore[no-untyped-def]
    w = scenario.wallet_file.wallet
    for profile in BUILTIN_PROFILES.values():
        free = privacy_cost(AnonsetEngine(AncestryGraph(w), profile), case.coins)
        cost = privacy_cost(
            AnonsetEngine(AncestryGraph(w), at_cost(profile)), case.coins
        )
        assert free.bits <= cost.bits + 1e-9
        for observer, c in cost.per_observer.items():
            assert math.isclose(free.per_observer[observer].loss_bits, c.loss_bits)


@pytest.mark.parametrize(("scenario", "case"), SPENDS)
def test_a_block_entry_is_never_milder(scenario, case) -> None:  # type: ignore[no-untyped-def]
    """Blocking every settable pair never gives a milder verdict than the
    built-in profile."""
    w = scenario.wallet_file.wallet
    for profile in BUILTIN_PROFILES.values():
        mild = evaluate_spend(
            w, case.coins, profile, height=case.height, destination=case.destination
        )
        hard = evaluate_spend(
            w,
            case.coins,
            blocked(profile),
            height=case.height,
            destination=case.destination,
        )
        assert hard.verdict >= mild.verdict
