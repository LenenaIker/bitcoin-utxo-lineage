"""Rules for the coins registered in the same coinjoin round.

TheGreyCow does not control the coinjoin client, so these rules only produce
exclusion recommendations ("exclude these coins from the next round"). R1 and
R2 apply because mixing coins of two groups, or a coin with what undoes its
mix, contaminates every output of the round. Remixing sisters is allowed.
"""

from __future__ import annotations

from dataclasses import replace

from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.rules.base import Context
from thegreycow.core.rules.findings import Finding
from thegreycow.core.rules.spend import r0_unlabelled, r1_groups, r2_undoes_mix


def coinjoin_findings(ctx: Context) -> list[Finding]:
    return [
        replace(f, verdict=Verdict.RECOMMENDATION, by_bits=False, bits=0.0)
        for rule in (r0_unlabelled, r1_groups, r2_undoes_mix)
        for f in rule(ctx)
    ]
