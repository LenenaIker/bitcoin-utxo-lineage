"""The behavioral-footprint diagnostic: the footprint of usage. Since
"footprint measured as linkage" it has no criterion; the measure that counts
is linking and identity (``linking``).

It is not the measure in use: the figures of the presentation come from
``chain``.

Can an analyst tell a TheGreyCow user from a Wasabi user by how they spend?
The analyst sees the chain only: transactions, their amounts and the day
they confirm. It never sees labels, groups or the policy. It knows
TheGreyCow (the code is free) and learns from labelled simulated spends: a
gradient-boosted tree classifier, cross-validated by wallet so it never
recognises a wallet it trained on.

Each spend that is not a coinjoin gets a vector of features. Spends the
analyst can link (common inputs and change, as in ``analyst``) form a
cluster; the evidence of a cluster is the sum of the log likelihood ratios
of its spends, as if they were independent. That overstates the evidence,
and with it the risk, which is the prudent side. With the adoption as the
prior, it gives the probability that the cluster belongs to a TheGreyCow
user.

Only this module uses NumPy and scikit-learn (dependency group ``sim``);
they are imported where the analysis needs them, so the features and the
simulation work without them.
"""

from __future__ import annotations

import csv
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from tgcsim.analyst import _Union
from tgcsim.policies import MAIN_POLICIES, POLICIES, profile_for
from tgcsim.scenario import CENTRAL, Scenario
from tgcsim.world import simulate
from thegreycow.core import TxType, Wallet

FEATURES = (
    "n_in",
    "n_out",
    "in_cj_equal",
    "in_cj_change",
    "in_plain",
    "siblings",
    "coinjoins",
    "age_min",
    "age_max",
    "denoms",
    "small_out_share",
)
"""What the analyst measures on each spend (all visible on chain):

- inputs and outputs;
- inputs that are equal outputs of a coinjoin, change of a coinjoin, or
  outputs of an ordinary transaction;
- ``siblings``: inputs that share their coinjoin with another input;
- ``coinjoins``: distinct coinjoins the inputs come from;
- days since the transaction that created each input (min and max);
- distinct denominations among the equal inputs;
- the smallest output over the sum of outputs (the analyst does not know
  which one is the change; 0 with a single output).

How many times a coin was remixed is not here: in a coinjoin the analyst
cannot tell which input paid for each equal output.
"""

ADOPTIONS = (0.01, 0.10, 0.50)
"""Share of TheGreyCow users among the wallets the analyst looks at. With 0
and 100 % there is nobody to tell apart."""

THRESHOLD = 0.9
"""A wallet is flagged when one of its clusters reaches this probability."""

CRITERION_ADOPTION = 0.10
CRITERION_SHARE = 0.05
"""Fixed before seeing the results: there is a footprint if, with 10 %
adoption, 5 % or more of TheGreyCow users are flagged."""

CLIP = 1e-3
"""Calibrated probabilities are kept in [CLIP, 1 - CLIP]: isotonic
calibration gives exact 0 and 1 on sparse regions, which would make one
spend decisive on its own."""

SCENARIOS: dict[str, Scenario] = {
    "t10-central": CENTRAL,
    "t10-no-errors": CENTRAL.without_errors(),
    "t10-taproot=0.2": replace(CENTRAL, taproot_destinations=0.2),
    "t10-taproot=0.4": replace(CENTRAL, taproot_destinations=0.4),
}
"""Scenarios of the study; the first two run by default, the rest on request."""
DEFAULT_SCENARIOS = ("t10-central", "t10-no-errors")


@dataclass(frozen=True)
class Spend:
    tx: str
    cluster: str
    """Representative coin of the cluster the analyst puts the spend in."""
    features: Mapping[str, float]


def spends(wallet: Wallet, tx_day: Mapping[str, int]) -> list[Spend]:
    """Every spend of the wallet that is not a coinjoin, as the analyst sees
    it, with the cluster it links the spend to."""
    created = {o.id: tx for tx in wallet.transactions for o in tx.outputs}
    amount = {o.id: o.amount for tx in wallet.transactions for o in tx.outputs}

    uf = _Union()
    for tx in wallet.transactions:
        own = [o.id for o in tx.outputs if o.own]
        for coin in own:
            uf.find(coin)
        if tx.type is TxType.RECEIVE:
            continue
        if tx.type is TxType.COINJOIN:
            assert tx.round is not None
            change = [o.id for o in tx.outputs if o.own and o.amount not in tx.round.k]
            if change:
                uf.union([*tx.inputs, *change])
            continue
        uf.union([*tx.inputs, *own])

    out: list[Spend] = []
    for tx in wallet.transactions:
        if tx.type in (TxType.RECEIVE, TxType.COINJOIN) or not tx.inputs:
            continue
        equal: list[str] = []
        cj_change = 0
        plain = 0
        per_cj: Counter[str] = Counter()
        for coin in tx.inputs:
            parent = created[coin]
            if parent.type is TxType.COINJOIN:
                assert parent.round is not None
                per_cj[parent.id] += 1
                if amount[coin] in parent.round.k:
                    equal.append(coin)
                else:
                    cj_change += 1
            else:
                plain += 1
        ages = [tx_day[tx.id] - tx_day[created[c].id] for c in tx.inputs]
        outs = [o.amount for o in tx.outputs]
        total_out = sum(outs)
        small = min(outs) / total_out if len(outs) > 1 and total_out > 0 else 0.0
        features = {
            "n_in": float(len(tx.inputs)),
            "n_out": float(len(outs)),
            "in_cj_equal": float(len(equal)),
            "in_cj_change": float(cj_change),
            "in_plain": float(plain),
            "siblings": float(sum(n for n in per_cj.values() if n > 1)),
            "coinjoins": float(len(per_cj)),
            "age_min": float(min(ages)),
            "age_max": float(max(ages)),
            "denoms": float(len({amount[c] for c in equal})),
            "small_out_share": small,
        }
        out.append(Spend(tx.id, uf.find(tx.inputs[0]), features))
    return out


# Simulation

Job = tuple[str, Scenario, str, int]
"""(scenario name, scenario, policy, seed)."""


def collect(job: Job) -> list[dict[str, Any]]:
    """One wallet-year and its spends, one row each."""
    name, sc, policy, seed = job
    run = simulate(sc, POLICIES[policy], profile_for(sc.target, policy), seed)
    w = run.world
    return [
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


def collect_all(
    scenarios: Mapping[str, Scenario],
    seeds: Iterable[int],
    jobs: int,
    out: Path,
) -> list[dict[str, Any]]:
    """Every scenario, both policies and every seed, written as they finish."""
    work: list[Job] = [
        (name, sc, policy, seed)
        for seed in seeds
        for name, sc in scenarios.items()
        for policy in MAIN_POLICIES
    ]
    fields = ["scenario", "policy", "seed", "tx", "cluster", *FEATURES]
    rows: list[dict[str, Any]] = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            for batch in pool.map(collect, work, chunksize=1):
                writer.writerows(batch)
                f.flush()
                rows.extend(batch)
    return rows


def read_spends(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        rows: list[dict[str, Any]] = []
        for row in csv.DictReader(f):
            parsed: dict[str, Any] = dict(row)
            parsed["seed"] = int(row["seed"])
            for name in FEATURES:
                parsed[name] = float(row[name])
            rows.append(parsed)
    return rows


# Analysis


@dataclass(frozen=True)
class Result:
    spends: int
    wallets: dict[str, int]
    """Wallet-years per policy."""
    auc: float
    """Out-of-fold AUC per spend."""
    feature_auc: dict[str, float]
    """AUC of each feature on its own, folded so that 0.5 is the floor."""
    importance: dict[str, float]
    """Drop of AUC when the feature is shuffled."""
    flagged: dict[float, tuple[float, float]]
    """Adoption -> (share of TheGreyCow users flagged, share of Wasabi users
    flagged by mistake)."""

    @property
    def footprint(self) -> bool:
        return self.flagged[CRITERION_ADOPTION][0] >= CRITERION_SHARE

    def rows(self, scenario: str) -> list[dict[str, Any]]:
        """Flat lines for a CSV summary."""
        base = {"scenario": scenario, "spends": self.spends, "auc": self.auc}
        base.update({f"wallets_{k}": v for k, v in self.wallets.items()})
        out = []
        for adoption, (tgc, wasabi) in sorted(self.flagged.items()):
            precision = (
                adoption * tgc / (adoption * tgc + (1 - adoption) * wasabi)
                if tgc or wasabi
                else 0.0
            )
            out.append(
                {
                    **base,
                    "adoption": adoption,
                    "tgc_flagged": tgc,
                    "wasabi_flagged": wasabi,
                    "precision": precision,
                    "footprint": self.footprint,
                }
            )
        return out


def analyse(
    rows: Sequence[Mapping[str, Any]],
    adoptions: Sequence[float] = ADOPTIONS,
    folds: int = 5,
    seed: int = 0,
) -> Result:
    """Train the analyst on one scenario's spends and measure what it does."""
    import numpy as np
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.inspection import permutation_importance
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import GroupKFold

    x = np.array([[float(r[f]) for f in FEATURES] for r in rows])
    y = np.array([1 if r["policy"] == "tgc" else 0 for r in rows])
    groups = np.array([int(r["seed"]) for r in rows])
    if len(set(y.tolist())) < 2:
        raise ValueError("the analyst needs spends of both policies")

    def model() -> Any:
        return CalibratedClassifierCV(
            HistGradientBoostingClassifier(random_state=seed),
            method="isotonic",
            cv=3,
        )

    # Both policies of a seed live the same year: keep them in one fold.
    oof = np.zeros(len(y))
    splitter = GroupKFold(n_splits=min(folds, len(set(groups.tolist()))))
    first: tuple[Any, Any, Any] | None = None
    for train, test in splitter.split(x, y, groups):
        fitted = model().fit(x[train], y[train])
        oof[test] = fitted.predict_proba(x[test])[:, 1]
        if first is None:
            first = (fitted, x[test], y[test])
    auc = float(roc_auc_score(y, oof))

    feature_auc = {}
    for j, name in enumerate(FEATURES):
        a = float(roc_auc_score(y, x[:, j])) if np.ptp(x[:, j]) else 0.5
        feature_auc[name] = max(a, 1 - a)
    assert first is not None
    perm = permutation_importance(
        first[0], first[1], first[2], scoring="roc_auc", n_repeats=5, random_state=seed
    )
    means = perm.importances_mean
    importance = {n: float(v) for n, v in zip(FEATURES, means, strict=True)}

    # Spend -> log likelihood ratio, undoing the training prior.
    prior = float(y.mean())
    p = np.clip(oof, CLIP, 1 - CLIP)
    llr = np.log(p / (1 - p)) - math.log(prior / (1 - prior))
    clusters: dict[tuple[int, str, str], float] = {}
    for r, value in zip(rows, llr, strict=True):
        key = (int(r["seed"]), str(r["policy"]), str(r["cluster"]))
        clusters[key] = clusters.get(key, 0.0) + float(value)

    seeds = sorted(set(groups.tolist()))
    wallets = {policy: len(seeds) for policy in MAIN_POLICIES}
    flagged: dict[float, tuple[float, float]] = {}
    for adoption in adoptions:
        prior_logit = math.log(adoption / (1 - adoption))
        hit: set[tuple[int, str]] = set()
        for (s, policy, _), evidence in clusters.items():
            if _sigmoid(prior_logit + evidence) >= THRESHOLD:
                hit.add((s, policy))
        tgc = sum(1 for _, pol in hit if pol == "tgc") / wallets["tgc"]
        was = sum(1 for _, pol in hit if pol == "wasabi") / wallets["wasabi"]
        flagged[adoption] = (tgc, was)
    return Result(len(rows), wallets, auc, feature_auc, importance, flagged)


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


def report(name: str, result: Result) -> str:
    """A short text summary for the terminal."""
    lines = [
        f"{name}: {result.spends} spends, wallets {result.wallets}, "
        f"AUC per spend {result.auc:.3f}",
    ]
    for adoption, (tgc, was) in sorted(result.flagged.items()):
        lines.append(
            f"  adoption {adoption:>4.0%}: TheGreyCow users flagged {tgc:.3f}, "
            f"Wasabi users flagged {was:.3f}"
        )
    top = sorted(result.importance.items(), key=lambda kv: -kv[1])[:5]
    lines.append(
        "  top features: "
        + ", ".join(f"{n} {v:.3f} (AUC {result.feature_auc[n]:.2f})" for n, v in top)
    )
    lines.append(f"  footprint: {'YES' if result.footprint else 'no'}")
    return "\n".join(lines)
