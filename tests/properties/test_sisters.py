"""Properties of the sisters setting over every spend of the scenarios."""

from __future__ import annotations

import math

import pytest
from scenario_loader import CaseKind, load_all

from thegreycow.core.privacy.evaluate import evaluate_spend
from thegreycow.core.privacy.params import BUILTIN_PROFILES, SisterTreatment, adjust
from thegreycow.core.privacy.verdict import Verdict

SPENDS = [
    pytest.param(s, c, id=f"{s.id}-{c.name}")
    for s in load_all()
    for c in s.cases
    if c.kind is CaseKind.SPEND
]

SISTER_RULES = {"R4", "R8"}


@pytest.mark.parametrize(("scenario", "case"), SPENDS)
def test_the_setting_moves_only_r4_and_r8(scenario, case) -> None:  # type: ignore[no-untyped-def]
    """With ``block`` every spend with R4 or R8 blocks; the bits and every
    other finding stay as with ``warn``."""
    w = scenario.wallet_file.wallet
    for profile in BUILTIN_PROFILES.values():
        reports = {
            t: evaluate_spend(
                w,
                case.coins,
                adjust(profile, {"sisters": t}),
                height=case.height,
                destination=case.destination,
            )
            for t in SisterTreatment
        }
        warn, block = reports[SisterTreatment.WARN], reports[SisterTreatment.BLOCK]
        assert math.isclose(warn.bits, block.bits)
        assert warn.rules == block.rules
        for a, b in zip(warn.findings, block.findings, strict=True):
            assert a.rule == b.rule
            if a.rule in SISTER_RULES:
                assert a.verdict is Verdict.STRONG_WARNING
                assert b.verdict is Verdict.BLOCK
            else:
                assert a.verdict == b.verdict
        if warn.rules & SISTER_RULES:
            assert block.verdict is Verdict.BLOCK
        else:
            assert warn.verdict == block.verdict
