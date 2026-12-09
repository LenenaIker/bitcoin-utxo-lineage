"""The measures of the presentation.

1. **Cost**, with a one-group user, because Wasabi does not tell groups
   apart: fees of the rounds per BTC deposited, rounds, and the cuts' fees
   apart.
2. **Privacy**, with several groups in both wallets: share of the sats
   deposited from P2P and from cash that the fixed analyst (``chain``) puts
   in a cluster with the user's identity, and the same share of what the
   wallet holds at the end, with the exact truth (``provenance``).
3. **Quality of the coinjoins:** ESORICS's A_d (Gavenda et al. 2025), on
   which the Wasabi user is calibrated, and, in shared rounds
   (``adoption``), what exposed participants take from everyone.
4. **Blocks and trail cuts:** payments blocked, cuts, what they cost and how
   long the payment waited.

Cost is compared at the same real privacy: each policy's cost against the
anonset of what it spends,
measured with one rule for both (``spent_privacy``), over several targets
(``curve_configs``), and read where the curves meet (``equal_privacy``).
Wasabi's score is not that rule: it gives a fresh coin that shares a round
with private ones part of their score.

TheGreyCow is run as it is today, with cuts (``tgc_cut``, ``tgc_ws_cut``),
and without them (``tgc``, ``tgc_ws``) to show what the cuts change.
"""

from __future__ import annotations

import itertools
import random
import statistics
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from tgcsim.chain import view
from tgcsim.metrics import measure as base_measure
from tgcsim.policies import POLICIES as ALL_POLICIES
from tgcsim.policies import profile_for
from tgcsim.provenance import held, provenance
from tgcsim.scenario import CENTRAL, TARGETS, Scenario
from tgcsim.world import Run, simulate
from thegreycow.core import AncestryGraph, AnonsetEngine, Observer, TxType, Wallet

VIDEO = replace(CENTRAL, round_payment_share=0.10)

POLICIES = ("wasabi", "tgc", "tgc_cut", "tgc_ws", "tgc_ws_cut")

GROUPS = ("KYC", "P2P", "cash")

KEPT = (
    "rounds",
    "fee_rounds",
    "fee_payments",
    "fee_other",
    "payments_done",
    "payments_blocked",
    "payments_unfunded",
    "consolidations",
    "consolidations_avoided",
    "esorics_a1",
    "esorics_a7",
    "esorics_a31",
    "esorics_a365",
    "remix_share",
    "final_outputs_unspent",
    "unspent_sats",
)
"""The measures kept from the sweep."""

SENSITIVITY: dict[str, tuple[float, ...]] = {
    "consolidate_probability": (0.02, 0.08),
    "toxic_probability": (0.0, 0.15),
    "group_probability": (0.0, 0.15),
    "collector_probability": (0.1,),
    "kyc_share": (0.06, 0.30),
    "feerate": (10.0,),
    "round_payment_share": (0.0, 0.30),
}
"""One factor at a time around the central scenario with target 10."""


def one_group(sc: Scenario) -> Scenario:
    """The same user with a single group, for the cost."""
    return replace(sc, class_weights=(("KYC", 1.0),), payee_class="KYC")


REAL_PROFILE = profile_for(10, "tgc")
"""One profile (its Sybil discount) to measure every policy's coins."""

LOW_ANONSET = 5.0
"""Below this, a spent coin counts as barely mixed."""


def spent_privacy(wallet: Wallet, payments: Sequence[str]) -> dict[str, float]:
    """Of the coins spent in ``payments``, weighted by amount: TheGreyCow's
    chain anonset with ``REAL_PROFILE`` (the minimum over a round's inputs,
    so another coin in the same round does not raise it), the share below
    ``LOW_ANONSET`` and Wasabi's score. The anonset depends only on a coin's
    ancestry, so it is the same at the end of the year as when spent."""
    engine = AnonsetEngine(AncestryGraph(wallet), REAL_PROFILE)
    outputs = wallet.outputs()
    wanted = set(payments)
    total = real = low = score = 0.0
    for tx in wallet.transactions:
        if tx.id not in wanted:
            continue
        for coin in tx.inputs:
            amount = outputs[coin][1].amount
            a = engine.anonset(coin, Observer.CHAIN)
            total += amount
            real += amount * a
            score += amount * engine.wasabi_anonset(coin)
            if a < LOW_ANONSET:
                low += amount
    if not total:
        return {"spent_anonset": 0.0, "spent_low": 0.0, "spent_wasabi": 0.0}
    return {
        "spent_anonset": real / total,
        "spent_low": low / total,
        "spent_wasabi": score / total,
    }


def configs() -> list[tuple[str, Scenario]]:
    """Central scenarios with several groups and with one, for each target,
    and the sensitivities with target 10."""
    out: list[tuple[str, Scenario]] = []
    for target in TARGETS:
        base = replace(VIDEO, target=target)
        out.append((f"t{target}-groups", base))
        out.append((f"t{target}-one-group", one_group(base)))
    base = replace(VIDEO, target=10)
    for name, values in SENSITIVITY.items():
        for value in values:
            tag = f"{name.removesuffix('_probability')}={value:g}"
            changes: dict[str, Any] = {name: value}
            out.append((f"t10-groups-{tag}", replace(base, **changes)))
    out.append(("t10-one-group-feerate=10", one_group(replace(base, feerate=10.0))))
    return out


CURVE_TARGETS = (5, 6, 7, 8, 10, 15, 20)
CURVE_POLICIES = ("wasabi", "tgc")


def curve_configs() -> list[tuple[str, Scenario]]:
    """The one-group user at each target of the cost curves."""
    return [
        (f"t{t}-one-group", one_group(replace(VIDEO, target=t))) for t in CURVE_TARGETS
    ]


def measure(run: Run) -> dict[str, Any]:
    w = run.world
    wallet = w.wallet
    base = base_measure(run)
    row: dict[str, Any] = {k: base[k] for k in KEPT}

    # 1. Cost
    deposited: dict[str, int] = dict.fromkeys(GROUPS, 0)
    deposits = []
    for tx in wallet.transactions:
        if tx.type is not TxType.RECEIVE:
            continue
        for o in tx.outputs:
            if o.own and o.founder is not None:
                deposits.append(o.id)
    mix = provenance(wallet)
    for coin in deposits:
        for g, v in mix[coin].items():
            if g in deposited:
                deposited[g] += round(v)
    total = sum(deposited.values())
    log = w.log
    row["deposited_sats"] = total
    row["fee_rounds_per_btc"] = log.fee_rounds / total * 1e8 if total else 0.0
    row["rounds_per_btc"] = log.rounds / total * 1e8 if total else 0.0
    cut_fees = log.fee_cut_mining + log.fee_cut_service
    row["fee_cuts"] = cut_fees
    row["fee_cuts_per_btc"] = cut_fees / total * 1e8 if total else 0.0
    row["fee_all"] = log.fee_rounds + log.fee_payments + log.fee_other + cut_fees
    row.update(spent_privacy(wallet, list(w.scripts)))

    # 2. Privacy
    seen = view(wallet, w.scripts)
    named_dep = dict.fromkeys(GROUPS, 0.0)
    for coin in deposits:
        if seen.identified(coin):
            for g, sats in mix[coin].items():
                if g in named_dep:
                    named_dep[g] += sats
    now = held(wallet, mix)
    named_now = dict.fromkeys(GROUPS, 0.0)
    for coin in wallet.unspent():
        if seen.identified(coin):
            for g, sats in mix[coin].items():
                if g in named_now:
                    named_now[g] += sats
    for g in GROUPS:
        row[f"deposited_{g}"] = deposited[g]
        row[f"linked_{g}"] = named_dep[g] / deposited[g] if deposited[g] else 0.0
        row[f"held_{g}"] = now.get(g, 0.0)
        row[f"held_linked_{g}"] = named_now[g] / now[g] if now.get(g) else 0.0
    other = deposited["P2P"] + deposited["cash"]
    row["linked_non_kyc"] = (
        (named_dep["P2P"] + named_dep["cash"]) / other if other else 0.0
    )
    held_other = now.get("P2P", 0.0) + now.get("cash", 0.0)
    row["held_linked_non_kyc"] = (
        (named_now["P2P"] + named_now["cash"]) / held_other if held_other else 0.0
    )
    row["changes_found"] = seen.changes_found
    row["payments_with_change"] = seen.payments_with_change

    # 4. Blocks and cuts
    row["cuts"] = log.cuts
    row["cut_coins"] = log.cut_coins
    row["payments_no_cut"] = log.payments_no_cut
    row["payments_after_cut"] = log.payments_after_cut
    row["payments_cut_failed"] = log.payments_cut_failed
    row["payments_still_blocked"] = log.payments_blocked - log.payments_after_cut
    row["payment_wait_days"] = (
        statistics.mean(log.payment_waits) if log.payment_waits else 0.0
    )
    return row


def run_one(job: tuple[str, Scenario, str, int]) -> dict[str, Any]:
    name, sc, policy, seed = job
    run = simulate(sc, ALL_POLICIES[policy], profile_for(sc.target, policy), seed)
    return {"config": name, "policy": policy, "seed": seed, **sc.row(), **measure(run)}


SUMMARY = (
    "rounds",
    "fee_rounds",
    "fee_rounds_per_btc",
    "fee_cuts",
    "fee_cuts_per_btc",
    "fee_all",
    "payments_done",
    "payments_blocked",
    "payments_still_blocked",
    "payments_unfunded",
    "payments_no_cut",
    "payments_after_cut",
    "payments_cut_failed",
    "payment_wait_days",
    "cuts",
    "linked_P2P",
    "linked_cash",
    "linked_non_kyc",
    "held_linked_non_kyc",
    "esorics_a1",
    "esorics_a365",
    "remix_share",
    "changes_found",
    "spent_anonset",
    "spent_low",
    "spent_wasabi",
)


def summarize(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mean, median and interquartile range per configuration and policy.
    The shares are means over wallets; so are the counts (a median of 0
    payments blocked would hide one a year)."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault((row["config"], row["policy"]), []).append(row)
    out = []
    for (config, policy), members in sorted(groups.items()):
        line: dict[str, Any] = {"config": config, "policy": policy, "n": len(members)}
        for key in SUMMARY:
            values = sorted(float(m[key]) for m in members)
            line[f"{key}_mean"] = statistics.mean(values)
            if len(values) > 1:
                q1, med, q3 = statistics.quantiles(values, n=4, method="inclusive")
            else:
                q1 = med = q3 = values[0]
            line[f"{key}_median"] = med
            line[f"{key}_q1"] = q1
            line[f"{key}_q3"] = q3
        out.append(line)
    return out


def paired(rows: Sequence[dict[str, Any]], a: str, b: str, key: str) -> list[float]:
    """Per configuration and seed, ``key`` of policy ``b`` minus that of
    ``a``: both lived the same year (common random numbers)."""
    by: dict[tuple[str, str, str], float] = {}
    for r in rows:
        by[(r["config"], str(r["seed"]), r["policy"])] = float(r[key])
    out = []
    for config, seed, policy in by:
        if policy == a and (config, seed, b) in by:
            out.append(by[(config, seed, b)] - by[(config, seed, a)])
    return out


def _mean_ci(values: Sequence[float]) -> tuple[float, float, float]:
    """Mean and its 95 % interval (normal approximation over seeds)."""
    m = statistics.mean(values)
    if len(values) < 2:
        return m, m, m
    half = 1.96 * statistics.stdev(values) / len(values) ** 0.5
    return m, m - half, m + half


HEADLINES: tuple[tuple[str, str, str, str], ...] = (
    ("cost", "one-group", "fee_rounds_per_btc", "sats of round fees per BTC"),
    ("cost", "one-group", "rounds", "rounds a year"),
    ("cost", "one-group", "fee_cuts", "sats of cuts a year"),
    ("privacy", "groups", "linked_cash", "cash deposited, linked to identity"),
    ("privacy", "groups", "linked_P2P", "P2P deposited, linked to identity"),
    ("privacy", "groups", "linked_non_kyc", "non-KYC deposited, linked"),
    ("privacy", "groups", "changes_found", "payment changes the analyst finds"),
    ("quality", "groups", "esorics_a1", "ESORICS A_1"),
    ("quality", "groups", "esorics_a365", "ESORICS A_365"),
    ("blocks", "groups", "payments_blocked", "payments blocked a year"),
    ("blocks", "groups", "payments_still_blocked", "still blocked after cuts"),
    ("blocks", "groups", "payments_no_cut", "blocked, no group pays alone"),
    ("blocks", "one-group", "payments_blocked", "payments blocked a year"),
    ("blocks", "one-group", "payments_still_blocked", "still blocked after cuts"),
    ("blocks", "one-group", "payment_wait_days", "days a cut payment waits"),
)
"""(measure, kind of wallet, column, what it is) for ``headlines``."""


ONLY_WHEN_CUT = ("payment_wait_days",)
"""Averaged over the wallets that made a payment after a cut."""


def _counts(row: dict[str, Any], key: str) -> bool:
    return key not in ONLY_WHEN_CUT or float(row["payments_after_cut"]) > 0


def headlines(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per target and headline: the mean of each policy with its interval,
    and the change of each TheGreyCow policy against Wasabi, paired by seed."""
    out = []
    for target in TARGETS:
        for measure_name, kind, key, what in HEADLINES:
            config = f"t{target}-{kind}"
            subset = [r for r in rows if r["config"] == config]
            if not subset:
                continue
            line: dict[str, Any] = {
                "target": target,
                "measure": measure_name,
                "wallet": kind,
                "column": key,
                "what": what,
            }
            for policy in POLICIES:
                values = [
                    float(r[key])
                    for r in subset
                    if r["policy"] == policy and _counts(r, key)
                ]
                if values:
                    m, lo, hi = _mean_ci(values)
                    line[policy] = m
                    line[f"{policy}_lo"] = lo
                    line[f"{policy}_hi"] = hi
            base = line.get("wasabi")
            if key in ONLY_WHEN_CUT:
                out.append(line)
                continue
            for policy in POLICIES[1:]:
                diffs = paired(subset, "wasabi", policy, key)
                if diffs and base:
                    m, lo, hi = _mean_ci(diffs)
                    line[f"{policy}_vs_wasabi"] = m / base
                    line[f"{policy}_vs_wasabi_lo"] = lo / base
                    line[f"{policy}_vs_wasabi_hi"] = hi / base
            out.append(line)
    return out


Point = tuple[int, float, float]
"""(target, real anonset of what is spent, round fees per BTC)."""


def _curve(by: dict[int, list[dict[str, Any]]], picks: Sequence[int]) -> list[Point]:
    """Means over the seeds at ``picks`` (indices, repeats allowed)."""
    out = []
    for target in sorted(by):
        rows = by[target]
        chosen = [rows[i] for i in picks]
        out.append(
            (
                target,
                statistics.mean(float(r["spent_anonset"]) for r in chosen),
                statistics.mean(float(r["fee_rounds_per_btc"]) for r in chosen),
            )
        )
    return out


def cost_at(curve: Sequence[Point], level: float) -> tuple[float, float, bool]:
    """Cost and target where ``curve`` reaches ``level`` of real anonset, by
    linear interpolation between the first two targets around it. When even
    the lowest target gives more than ``level``, its cost and True: an upper
    bound, because that privacy costs no more than that."""
    first = curve[0]
    if level <= first[1]:
        return first[2], float(first[0]), True
    for (t0, a0, c0), (t1, a1, c1) in itertools.pairwise(curve):
        if a0 <= level <= a1 and a1 > a0:
            f = (level - a0) / (a1 - a0)
            return c0 + f * (c1 - c0), t0 + f * (t1 - t0), False
    raise ValueError(f"the curve never reaches an anonset of {level:.1f}")


def first_at(curve: Sequence[Point], level: float) -> int:
    """Index of the cheapest target of ``curve`` that gives at least
    ``level``: a target the user can choose, not an interpolation (the
    rounds are whole, so the curve jumps between targets)."""
    for i, (_, a, _) in enumerate(curve):
        if a >= level:
            return i
    raise ValueError(f"the curve never reaches an anonset of {level:.1f}")


def _by_target(
    rows: Sequence[dict[str, Any]], policy: str
) -> dict[int, list[dict[str, Any]]]:
    by: dict[int, list[dict[str, Any]]] = {}
    for r in rows:
        if r["policy"] == policy:
            by.setdefault(int(r["target"]), []).append(r)
    for members in by.values():
        members.sort(key=lambda r: int(r["seed"]))
    return by


def equal_privacy(
    rows: Sequence[dict[str, Any]], base: str = "tgc", draws: int = 1000
) -> list[dict[str, Any]]:
    """For each of Wasabi's targets: the real anonset of what Wasabi spends,
    its cost, and what ``base`` costs for that same real anonset, both
    interpolated and at the cheapest target that gives at least as much
    (``first_at``, the figure that holds without interpolating). The 95 %
    interval resamples the seeds (the same for both policies, which lived
    the same years)."""
    wasabi = _by_target(rows, "wasabi")
    other = _by_target(rows, base)
    seeds = [int(r["seed"]) for r in next(iter(wasabi.values()))]
    for by in (wasabi, other):
        for members in by.values():
            if [int(r["seed"]) for r in members] != seeds:
                raise ValueError("every target needs the same seeds")
    everyone = list(range(len(seeds)))
    rng = random.Random(0)
    samples = [[rng.randrange(len(seeds)) for _ in everyone] for _ in range(draws)]
    w_curve = _curve(wasabi, everyone)
    o_curve = _curve(other, everyone)
    out = []
    for i, (target, level, cost) in enumerate(w_curve):
        o_cost, o_target, bound = cost_at(o_curve, level)
        j = first_at(o_curve, level)
        changes = []
        chosen = []
        for picks in samples:
            _, lv, c = _curve(wasabi, picks)[i]
            o_picks = _curve(other, picks)
            oc, _, _ = cost_at(o_picks, lv)
            changes.append(oc / c - 1)
            chosen.append(o_picks[j][2] / c - 1)
        changes.sort()
        chosen.sort()
        out.append(
            {
                "wasabi_target": target,
                "wasabi_spent_anonset": level,
                "wasabi_fee_per_btc": cost,
                f"{base}_target": o_target,
                f"{base}_fee_per_btc": o_cost,
                f"{base}_upper_bound": bound,
                "change": o_cost / cost - 1,
                "change_lo": changes[int(0.025 * draws)],
                "change_hi": changes[int(0.975 * draws) - 1],
                f"{base}_chosen_target": o_curve[j][0],
                f"{base}_chosen_spent_anonset": o_curve[j][1],
                f"{base}_chosen_fee_per_btc": o_curve[j][2],
                "chosen_change": o_curve[j][2] / cost - 1,
                "chosen_change_lo": chosen[int(0.025 * draws)],
                "chosen_change_hi": chosen[int(0.975 * draws) - 1],
            }
        )
    return out


def curves(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each policy's cost curve: per target, the real anonset of what it
    spends and its round fees per BTC, with 95 % intervals over seeds."""
    out = []
    for policy in CURVE_POLICIES:
        for target, members in sorted(_by_target(rows, policy).items()):
            line: dict[str, Any] = {"policy": policy, "target": target}
            for key in (
                "spent_anonset",
                "spent_low",
                "spent_wasabi",
                "fee_rounds_per_btc",
                "rounds",
            ):
                m, lo, hi = _mean_ci([float(r[key]) for r in members])
                line[key] = m
                line[f"{key}_lo"] = lo
                line[f"{key}_hi"] = hi
            out.append(line)
    return out
