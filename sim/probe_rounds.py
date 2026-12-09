"""Where the coins of each round come from, by policy. Run from the repository root:

PYTHONPATH=sim uv run --group sim python sim/probe_rounds.py t10-one-group
"""

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor

from tgcsim import world
from tgcsim.policies import POLICIES, profile_for
from tgcsim.scenario import sweep_scenarios

POLICY_NAMES = ("wasabi", "tgc_ws", "tgc")
SEEDS = range(10)


def probe(args: tuple[str, str, int]) -> tuple[str, Counter[str]]:
    config, policy, seed = args
    sc = dict(sweep_scenarios())[config]
    stats: Counter[str] = Counter()
    original = world.World.mix

    def mix(self: world.World, inputs: Sequence[str], denoms: Sequence[int]) -> bool:
        outputs = self.wallet.outputs()
        kinds = []
        for coin in inputs:
            kind = outputs[coin][0].type.name
            if kind == "COINJOIN":
                kind += "-private" if self.wasabi_private(coin) else "-open"
            kinds.append(kind)
        before = self.log.fee_rounds
        ok = original(self, inputs, denoms)
        if not ok:
            stats["failed"] += 1
            return ok
        stats["rounds"] += 1
        stats["inputs"] += len(inputs)
        stats["outputs"] += len(self.wallet.transactions[-1].outputs)
        stats["fee"] += self.log.fee_rounds - before
        stats.update(f"in:{k}" for k in kinds)
        if len(inputs) == 1:
            stats[f"solo:{kinds[0]}"] += 1
        return ok

    world.World.mix = mix  # type: ignore[method-assign]
    world.simulate(sc, POLICIES[policy], profile_for(sc.target, policy), seed)
    return policy, stats


def main(config: str) -> None:
    work = [(config, p, s) for s in SEEDS for p in POLICY_NAMES]
    totals = {p: Counter[str]() for p in POLICY_NAMES}
    with ProcessPoolExecutor() as ex:
        for policy, stats in ex.map(probe, work):
            totals[policy].update(stats)
    n = len(SEEDS)
    for policy, st in totals.items():
        print(f"== {policy} ({n} seeds, per wallet)")
        for key in sorted(st):
            print(f"  {key:28s} {st[key] / n:10.1f}")
        rounds = st["rounds"] or 1
        print(
            f"  fee/round {st['fee'] / rounds:.0f}"
            f"  inputs/round {st['inputs'] / rounds:.2f}"
            f"  outputs/round {st['outputs'] / rounds:.2f}"
        )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "t10-one-group")
