"""Tests of the footprint study."""

from __future__ import annotations

import random
from dataclasses import replace
from typing import Any

import pytest
from tgcsim import footprint
from tgcsim.scenario import CENTRAL

from thegreycow.core import (
    FounderClass,
    Output,
    RoundInfo,
    Tx,
    TxType,
    Wallet,
    add_deposit,
    add_payment,
)


def _small_wallet() -> tuple[Wallet, dict[str, int]]:
    """Two deposits, one coinjoin with two equal outputs and change, and a
    payment with both equal outputs."""
    w = Wallet(founders={}, transactions=())
    a = add_deposit(w, 120_000, FounderClass.KYC)
    b = add_deposit(a.wallet, 90_000, FounderClass.KYC)
    w = b.wallet
    cj = Tx(
        "cj1",
        TxType.COINJOIN,
        (a.outputs[0], b.outputs[0]),
        (
            Output("cj1:0", 100_000, True, vout=0),
            Output("cj1:1", 100_000, True, vout=1),
            Output("cj1:2", 9_000, True, vout=2),
        ),
        round=RoundInfo(k={100_000: 9}, foreign_inputs=200),
    )
    w = replace(w, transactions=(*w.transactions, cj))
    pay = add_payment(w, ["cj1:0", "cj1:1"], 150_000, fee=500, address="shop")
    days = {a.tx: 0, b.tx: 1, "cj1": 2, pay.tx: 9}
    return pay.wallet, days


def test_features_of_a_spend_as_the_chain_shows_it() -> None:
    wallet, days = _small_wallet()
    [spend] = footprint.spends(wallet, days)
    f = spend.features
    assert f["n_in"] == 2
    assert f["n_out"] == 2
    assert f["in_cj_equal"] == 2
    assert f["in_cj_change"] == 0
    assert f["in_plain"] == 0
    assert f["siblings"] == 2
    assert f["coinjoins"] == 1
    assert f["age_min"] == f["age_max"] == 7
    assert f["denoms"] == 1
    assert f["small_out_share"] == pytest.approx(49_500 / 199_500)


def test_spends_linked_by_change_share_a_cluster() -> None:
    wallet, days = _small_wallet()
    change = next(o.id for o in wallet.transactions[-1].outputs if o.own)
    again = add_payment(wallet, [change], 20_000, fee=300, address="p2p")
    days = {**days, again.tx: 12}
    first, second = footprint.spends(again.wallet, days)
    assert first.cluster == second.cluster


def test_collect_is_deterministic() -> None:
    sc = replace(CENTRAL, weeks=4)
    job = ("short", sc, "wasabi", 3)
    assert footprint.collect(job) == footprint.collect(job)


def _synthetic(
    seeds: int, tgc_feature: Any, wasabi_feature: Any, rng: random.Random
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for seed in range(seeds):
        for policy, draw in (("tgc", tgc_feature), ("wasabi", wasabi_feature)):
            for i in range(4):
                row: dict[str, Any] = {
                    "scenario": "s",
                    "policy": policy,
                    "seed": seed,
                    "tx": f"t{i}",
                    "cluster": f"c{i % 2}",
                }
                for name in footprint.FEATURES:
                    row[name] = float(rng.randint(0, 5))
                row["n_out"] = draw(rng)
                rows.append(row)
    return rows


def test_analyst_finds_nothing_when_policies_spend_alike() -> None:
    pytest.importorskip("sklearn")
    rng = random.Random(1)
    same = lambda r: float(r.randint(1, 2))  # noqa: E731
    result = footprint.analyse(_synthetic(60, same, same, rng))
    assert 0.4 < result.auc < 0.6
    assert result.flagged[0.10][0] < footprint.CRITERION_SHARE
    assert not result.footprint


def test_analyst_finds_a_planted_difference() -> None:
    pytest.importorskip("sklearn")
    rng = random.Random(2)
    result = footprint.analyse(
        _synthetic(60, lambda r: 1.0, lambda r: float(r.randint(1, 2)), rng)
    )
    assert result.auc > 0.7
    assert max(result.feature_auc, key=lambda k: result.feature_auc[k]) == "n_out"
    assert result.flagged[0.50][0] > result.flagged[0.50][1]


def test_change_rows_hide_the_order_and_keep_the_types() -> None:
    from tgcsim import linking

    wallet, days = _small_wallet()
    pay = wallet.transactions[-1].id
    [row] = linking.change_rows(wallet, days, {pay: ("p2wpkh", "p2tr")}, [100_000])
    change_is_a = row["label"] == 1
    assert row["a_taproot"] == float(change_is_a)
    assert row["b_taproot"] == float(not change_is_a)
    assert row["same_type"] == 0
    assert row["in_cj_equal"] == 2
    assert row["a_share"] == pytest.approx(
        (49_500 if change_is_a else 150_000) / 199_500
    )


def test_a_missed_change_breaks_the_link() -> None:
    from tgcsim.analyst import analyse

    w = Wallet(founders={}, transactions=())
    deposit = add_deposit(w, 500_000, FounderClass.P2P_TRACE)
    first = add_payment(
        deposit.wallet, deposit.outputs, 100_000, fee=300, address="shop"
    )
    change = next(o.id for o in first.wallet.transactions[-1].outputs if o.own)
    second = add_payment(first.wallet, [change], 50_000, fee=300, address="kyc")
    known = analyse(second.wallet)
    missed = analyse(second.wallet, hidden_change={first.tx})
    # The payment to an exchange names its cluster: with the first change
    # found, the P2P deposit is in it; with it missed, it is not.
    assert known.identified_deposits.get("P2P", 0) == 1
    assert missed.identified_deposits.get("P2P", 0) == 0


def test_sign_test() -> None:
    from tgcsim.linking import sign_test

    assert sign_test(0, 0) == 1.0
    assert sign_test(5, 5) > 0.5
    assert sign_test(15, 1) < 0.001


def test_linking_end_to_end_on_short_years() -> None:
    pytest.importorskip("sklearn")
    from tgcsim import linking

    sc = replace(CENTRAL, weeks=6, taproot_destinations=0.1)
    found = [
        linking.collect(("s", sc, p, seed))
        for seed in (1, 2, 3)
        for p in ("wasabi", "tgc")
    ]
    result = linking.measure_linking(found)
    assert set(result.accuracy) <= {"wasabi", "tgc"}
    assert {c.mode for c in result.comparisons} == set(linking.MODES)
    oracle = {c.measure: c for c in result.comparisons if c.mode == "oracle"}
    none = {c.measure: c for c in result.comparisons if c.mode == "none"}
    for m in linking.MEASURES:
        for p in ("wasabi", "tgc"):
            assert none[m].median[p] <= oracle[m].median[p] + 1e-9
