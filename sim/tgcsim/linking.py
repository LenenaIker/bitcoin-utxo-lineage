"""The main measure: linking and identity ("footprint measured as
linkage").

It is not the measure in use: the figures of the presentation come from
``chain``.

What matters is not whether an analyst can tell that someone uses
TheGreyCow, but whether it links their coins or reaches their identity. A
strong analyst knows the code of both policies and learns, from labelled
simulated payments, which of the two outputs of a payment is the change.
Every change it finds links the payment to the later spends of that change;
a change it misses stays apart. On top of that it uses the three signals of
``analyst``.

Each wallet is measured three ways: with an oracle that knows every change
(an upper bound), with the learned change detection,
and with no change link at all. Both policies live the same year for each
seed, so the comparison is paired by seed.

Only this module and ``footprint`` use NumPy and scikit-learn (dependency
group ``sim``), imported where the analysis needs them.
"""

from __future__ import annotations

import math
import pickle
import statistics
import zlib
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tgcsim import coordinator
from tgcsim.analyst import Exposure, analyse
from tgcsim.footprint import spends
from tgcsim.policies import MAIN_POLICIES, POLICIES, profile_for
from tgcsim.scenario import Scenario
from tgcsim.world import simulate
from thegreycow.core import TxType, Wallet

CHANGE_FEATURES = (
    "a_taproot",
    "b_taproot",
    "same_type",
    "a_share",
    "a_denom",
    "b_denom",
    "n_in",
    "in_cj_equal",
    "age_min",
)
"""What the analyst sees of a payment with two outputs, a and b, in an
order that says nothing (a hash of the transaction): their script types,
a's share of the outputs, whether each is a standard denomination, and the
inputs. The script type of the inputs is not modelled."""

MEASURES = ("cross_group_clusters", "named_non_kyc_share", "identified_share")
"""Per wallet, lower is better: clusters holding deposits of two or more
groups, share of non-KYC deposits in a cluster with a name, and share of
unspent sats in a named cluster."""

MODES = ("oracle", "learned", "none")


@dataclass(frozen=True)
class Collected:
    scenario: str
    policy: str
    seed: int
    wallet: Wallet
    spends: list[dict[str, Any]]
    """Rows for ``footprint`` (the diagnostic)."""
    payments: list[dict[str, Any]]
    """One row per payment with change: its id, features and label."""


def change_rows(
    wallet: Wallet,
    tx_day: Mapping[str, int],
    scripts: Mapping[str, tuple[str, str]],
    denominations: Iterable[int],
) -> list[dict[str, Any]]:
    created = {o.id: tx for tx in wallet.transactions for o in tx.outputs}
    denoms = set(denominations)
    rows = []
    for tx in wallet.transactions:
        if tx.id not in scripts or len(tx.outputs) != 2:
            continue
        own = [o.own for o in tx.outputs]
        if sum(own) != 1:
            continue
        pay_script, change_script = scripts[tx.id]
        change = next(o for o in tx.outputs if o.own)
        payment = next(o for o in tx.outputs if not o.own)
        outs = [(payment, pay_script, 0), (change, change_script, 1)]
        if zlib.crc32(tx.id.encode()) % 2:
            outs.reverse()
        (a, a_type, a_is_change), (b, b_type, _) = outs
        parents = [created[c] for c in tx.inputs]
        rows.append(
            {
                "tx": tx.id,
                "label": a_is_change,
                "a_taproot": float(a_type == "p2tr"),
                "b_taproot": float(b_type == "p2tr"),
                "same_type": float(a_type == b_type),
                "a_share": a.amount / (a.amount + b.amount),
                "a_denom": float(a.amount in denoms),
                "b_denom": float(b.amount in denoms),
                "n_in": float(len(tx.inputs)),
                "in_cj_equal": float(
                    sum(
                        1
                        for c, p in zip(tx.inputs, parents, strict=True)
                        if p.type is TxType.COINJOIN
                        and p.round is not None
                        and wallet.outputs()[c][1].amount in p.round.k
                    )
                ),
                "age_min": float(min(tx_day[tx.id] - tx_day[p.id] for p in parents)),
            }
        )
    return rows


Job = tuple[str, Scenario, str, int]


def collect(job: Job) -> Collected:
    name, sc, policy, seed = job
    run = simulate(sc, POLICIES[policy], profile_for(sc.target, policy), seed)
    w = run.world
    spend_rows = [
        {
            "scenario": name,
            "policy": policy,
            "seed": seed,
            "tx": s.tx,
            "cluster": s.cluster,
            **s.features,
        }
        for s in spends(w.wallet, w.tx_day)
    ]
    denoms = coordinator.standard_denominations(sc.min_output)
    return Collected(
        name,
        policy,
        seed,
        w.wallet,
        spend_rows,
        change_rows(w.wallet, w.tx_day, w.scripts, denoms),
    )


def collect_all(
    scenarios: Mapping[str, Scenario], seeds: Iterable[int], jobs: int, out: Path
) -> list[Collected]:
    work: list[Job] = [
        (name, sc, policy, seed)
        for seed in seeds
        for name, sc in scenarios.items()
        for policy in MAIN_POLICIES
    ]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        found = list(pool.map(collect, work, chunksize=1))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        pickle.dump(found, f)
    return found


def load(path: Path) -> list[Collected]:
    with path.open("rb") as f:
        found: list[Collected] = pickle.load(f)  # our own results file
    return found


# Analysis


def detect_change(
    found: Sequence[Collected], folds: int = 5, seed: int = 0
) -> tuple[dict[tuple[str, int], set[str]], dict[str, float]]:
    """Out-of-fold change detection for every payment. Returns, per (policy,
    seed), the payments whose change the analyst missed, and the share it
    finds per policy."""
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.model_selection import GroupKFold

    rows = [(c, r) for c in found for r in c.payments]
    missed: dict[tuple[str, int], set[str]] = {(c.policy, c.seed): set() for c in found}
    if not rows:
        return missed, {}
    x = np.array([[float(r[f]) for f in CHANGE_FEATURES] for _, r in rows])
    y = np.array([int(r["label"]) for _, r in rows])
    groups = np.array([c.seed for c, _ in rows])
    pred = np.zeros(len(y), dtype=int)
    n_groups = len(set(groups.tolist()))
    if n_groups < 2 or len(set(y.tolist())) < 2:
        pred[:] = round(float(y.mean()))
    else:
        splitter = GroupKFold(n_splits=min(folds, n_groups))
        for train, test in splitter.split(x, y, groups):
            model = HistGradientBoostingClassifier(random_state=seed)
            model.fit(x[train], y[train])
            pred[test] = model.predict(x[test])
    hits: dict[str, list[int]] = {}
    for (c, r), p, label in zip(rows, pred, y, strict=True):
        ok = int(p == label)
        hits.setdefault(c.policy, []).append(ok)
        if not ok:
            missed[(c.policy, c.seed)].add(str(r["tx"]))
    accuracy = {policy: sum(v) / len(v) for policy, v in hits.items()}
    return missed, accuracy


def wallet_measures(wallet: Wallet, exposure: Exposure) -> dict[str, float]:
    unspent = wallet.unspent()
    outputs = wallet.outputs()
    total = sum(outputs[c][1].amount for c in unspent)
    named = exposure.identified_deposits
    other = exposure.deposits.get("P2P", 0) + exposure.deposits.get("cash", 0)
    return {
        "cross_group_clusters": float(exposure.cross_group_clusters),
        "named_non_kyc_share": (
            (named.get("P2P", 0) + named.get("cash", 0)) / other if other else 0.0
        ),
        "identified_share": exposure.identified_unspent_sats / total if total else 0.0,
    }


@dataclass(frozen=True)
class Comparison:
    measure: str
    mode: str
    median: dict[str, float]
    q1: dict[str, float]
    q3: dict[str, float]
    worse: int
    """Seeds where TheGreyCow comes out worse than Wasabi alone."""
    better: int
    p_worse: float
    """One-sided sign test: chance of at least ``worse`` worse seeds out of
    ``worse + better`` if neither policy were worse."""

    @property
    def tgc_worse(self) -> bool:
        return self.worse > self.better and self.p_worse < 0.05


@dataclass(frozen=True)
class Linking:
    accuracy: dict[str, float]
    comparisons: list[Comparison]

    @property
    def passes(self) -> bool:
        """The criterion, with the learned analyst: TheGreyCow is never
        worse than Wasabi alone beyond the noise between seeds."""
        return not any(c.tgc_worse for c in self.comparisons if c.mode == "learned")

    def rows(self, scenario: str) -> list[dict[str, Any]]:
        out = []
        for c in self.comparisons:
            row: dict[str, Any] = {"scenario": scenario, "measure": c.measure}
            row["mode"] = c.mode
            for policy in MAIN_POLICIES:
                row[f"{policy}_median"] = c.median[policy]
                row[f"{policy}_q1"] = c.q1[policy]
                row[f"{policy}_q3"] = c.q3[policy]
            row.update(worse=c.worse, better=c.better, p_worse=c.p_worse)
            row.update({f"change_found_{k}": v for k, v in self.accuracy.items()})
            out.append(row)
        return out


def measure_linking(found: Sequence[Collected]) -> Linking:
    """One scenario: change detection, then the three analysts per wallet."""
    missed, accuracy = detect_change(found)
    values: dict[tuple[str, str, int], dict[str, float]] = {}
    for c in found:
        every = {str(r["tx"]) for r in c.payments}
        hidden = {"oracle": set(), "learned": missed[(c.policy, c.seed)], "none": every}
        for mode in MODES:
            exposure = analyse(c.wallet, hidden[mode])
            values[(mode, c.policy, c.seed)] = wallet_measures(c.wallet, exposure)
    seeds = sorted({c.seed for c in found})
    comparisons = []
    for mode in MODES:
        for m in MEASURES:
            per: dict[str, list[float]] = {p: [] for p in MAIN_POLICIES}
            worse = better = 0
            for s in seeds:
                a = values.get((mode, "tgc", s))
                b = values.get((mode, "wasabi", s))
                if a is None or b is None:
                    continue
                per["tgc"].append(a[m])
                per["wasabi"].append(b[m])
                if a[m] > b[m] + 1e-12:
                    worse += 1
                elif a[m] < b[m] - 1e-12:
                    better += 1
            quart = {p: _quartiles(v) for p, v in per.items()}
            comparisons.append(
                Comparison(
                    m,
                    mode,
                    {p: q[1] for p, q in quart.items()},
                    {p: q[0] for p, q in quart.items()},
                    {p: q[2] for p, q in quart.items()},
                    worse,
                    better,
                    sign_test(worse, better),
                )
            )
    return Linking(accuracy, comparisons)


def sign_test(worse: int, better: int) -> float:
    """P(X >= worse) for X ~ Binomial(worse + better, 1/2)."""
    n = worse + better
    if n == 0:
        return 1.0
    hits = sum(math.comb(n, k) for k in range(worse, n + 1))
    return float(hits / 2**n)


def _quartiles(values: Sequence[float]) -> tuple[float, float, float]:
    if not values:
        return (0.0, 0.0, 0.0)
    if len(values) == 1:
        return (values[0], values[0], values[0])
    q1, med, q3 = statistics.quantiles(sorted(values), n=4, method="inclusive")
    return q1, med, q3


def report(name: str, result: Linking) -> str:
    acc = ", ".join(f"{p} {v:.3f}" for p, v in sorted(result.accuracy.items()))
    lines = [f"{name}: change found by the analyst: {acc}"]
    for c in result.comparisons:
        lines.append(
            f"  {c.mode:<8} {c.measure:<21} tgc {c.median['tgc']:.3f} "
            f"[{c.q1['tgc']:.3f}, {c.q3['tgc']:.3f}]  wasabi "
            f"{c.median['wasabi']:.3f} [{c.q1['wasabi']:.3f}, "
            f"{c.q3['wasabi']:.3f}]  worse {c.worse} better {c.better} "
            f"p {c.p_worse:.3f}" + ("  TGC WORSE" if c.tgc_worse else "")
        )
    lines.append(
        f"  criterion (learned analyst): {'met' if result.passes else 'NOT met'}"
    )
    return "\n".join(lines)
