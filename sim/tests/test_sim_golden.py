"""Characterization of the simulator: short years with fixed seeds, compared
with stored figures (tests/golden/sim; see tests/characterization.py).
Generated from a6cd20a. The simulator is parked, but it runs on the core,
so a refactor of the core that moved its figures would show here."""

from __future__ import annotations

from dataclasses import replace

from characterization import check, dumps
from tgcsim import sweep, video
from tgcsim.scenario import CENTRAL

WEEKS = 13
"""A quarter: long enough for rounds, payments and blocks, short enough
for make check."""

VIDEO_SEEDS = (1, 3, 6)
"""With WEEKS, seed 3 has a payment blocked without a cut and seed 6 a cut
(policy tgc_cut)."""


def test_video_measures() -> None:
    groups = replace(video.VIDEO, weeks=WEEKS)
    rows = [
        video.run_one(("groups", groups, policy, seed))
        for policy in video.POLICIES
        for seed in VIDEO_SEEDS
    ]
    one = video.one_group(groups)
    rows += [
        video.run_one(("one-group", one, policy, 1)) for policy in ("wasabi", "tgc_cut")
    ]
    check("sim/video.json", dumps({"rows": rows, "summary": video.summarize(rows)}))


def test_delivery_a_measures() -> None:
    sc = replace(CENTRAL, weeks=WEEKS)
    rows = [
        sweep.run_one(("central", sc, policy, seed))
        for policy in ("wasabi", "tgc")
        for seed in (1, 2)
    ]
    check("sim/rounds.json", dumps({"rows": rows, "summary": sweep.summarize(rows)}))
