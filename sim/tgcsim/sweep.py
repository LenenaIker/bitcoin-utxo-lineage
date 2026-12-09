"""Runs over many seeds, in parallel, and their summary (median and IQR).

``run_one`` and ``summarize`` back the sweep commands; ``video`` has its own.
``run_all``, ``read_rows`` and ``write_rows`` serve every command.
"""

from __future__ import annotations

import csv
import statistics
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from tgcsim.metrics import measure
from tgcsim.policies import MAIN_POLICIES, POLICIES, profile_for
from tgcsim.scenario import Scenario
from tgcsim.world import simulate

Job = tuple[str, Scenario, str, int]
"""(configuration name, scenario, policy, seed)."""


def run_one(job: Job) -> dict[str, Any]:
    name, sc, policy, seed = job
    run = simulate(sc, POLICIES[policy], profile_for(sc.target, policy), seed)
    return {"config": name, "policy": policy, "seed": seed, **sc.row(), **measure(run)}


def run_all(
    configs: Sequence[tuple[str, Scenario]],
    seeds: Iterable[int],
    jobs: int,
    out: Path,
    policies: Sequence[str] = MAIN_POLICIES,
    runner: Callable[[Job], dict[str, Any]] = run_one,
) -> list[dict[str, Any]]:
    """Every configuration, policy and seed; one CSV row each, written as
    they finish so a long sweep can be followed and is not lost."""
    work: list[Job] = [
        (name, sc, policy, seed)
        for seed in seeds
        for name, sc in configs
        for policy in policies
    ]
    rows: list[dict[str, Any]] = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer: csv.DictWriter[str] | None = None
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            for row in pool.map(runner, work, chunksize=1):
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=list(row))
                    writer.writeheader()
                writer.writerow(row)
                f.flush()
                rows.append(row)
    return rows


SUMMARY = (
    "rounds",
    "fee_total",
    "fee_rounds",
    "payments_blocked",
    "undone_mixes",
    "coins_at_target",
    "sats_at_target",
    "unspent_coins",
    "cross_group_clusters",
    "cross_group_merges",
    "cross_group_link",
    "cross_kyc_merges",
    "cross_kyc_link",
    "cross_trail_cash_merges",
    "cross_trail_cash_link",
    "fee_final_spend",
    "fee_final_spend_10",
    "fee_total_with_final",
    "named_non_kyc_share",
    "identified_unspent_sats",
    "esorics_a1",
    "esorics_a365",
    "final_outputs_unspent",
    "remix_share",
)


def summarize(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Median and interquartile range per configuration and policy."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault((row["config"], row["policy"]), []).append(row)
    out = []
    for (config, policy), members in groups.items():
        line: dict[str, Any] = {"config": config, "policy": policy, "n": len(members)}
        for key in SUMMARY:
            values = sorted(float(m[key]) for m in members)
            q1, med, q3 = _quartiles(values)
            line[key] = med
            line[f"{key}_q1"] = q1
            line[f"{key}_q3"] = q3
        out.append(line)
    return out


def _quartiles(values: Sequence[float]) -> tuple[float, float, float]:
    if len(values) == 1:
        return values[0], values[0], values[0]
    q1, med, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return q1, med, q3


def read_rows(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(rows: Sequence[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
