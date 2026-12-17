"""Properties of trail cuts over every unspent coin of the scenarios."""

from __future__ import annotations

from dataclasses import replace

import pytest
from scenario_loader import load_all

from thegreycow.core.cuts.cuts import CutQuality, status
from thegreycow.core.model.domain import (
    Cut,
    Output,
    Tx,
    TxType,
    Wallet,
    is_revelation_founder,
)
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.anonset import AnonsetEngine
from thegreycow.core.privacy.evaluate import evaluate_spend
from thegreycow.core.privacy.params import BUILTIN_PROFILES

COINS = [
    pytest.param(s.wallet_file.wallet, coin, id=f"{s.id}-{coin}")
    for s in load_all()
    if not s.wallet_file.wallet.cuts
    for coin in s.wallet_file.wallet.unspent()
    if not AncestryGraph(s.wallet_file.wallet).is_virtual(coin)
    and not AncestryGraph(s.wallet_file.wallet).unlabelled_roots(coin)
]


def cut(wallet: Wallet, coin: str, wait: int, amount: int) -> Wallet:
    """``coin`` goes out whole at height 10 000 and comes back ``wait``
    blocks later with ``amount``."""
    sent = wallet.outputs()[coin][1].amount
    out = Tx(
        "cut-out", TxType.NORMAL, (coin,), (Output("svc", sent, own=False),), 10_000
    )
    back = Tx(
        "cut-back",
        TxType.RECEIVE,
        (),
        (Output("ret", amount, own=True),),
        10_000 + wait,
    )
    return replace(
        wallet,
        transactions=(*wallet.transactions, out, back),
        cuts=(Cut("p", sent=(coin,), returns=("ret",)),),
        tip_height=None,
    )


@pytest.mark.parametrize(("wallet", "coin"), COINS)
def test_a_weak_cut_is_like_no_cut(wallet: Wallet, coin: str) -> None:
    amount = wallet.outputs()[coin][1].amount
    w = cut(wallet, coin, 5, amount)
    assert status(w, w.cuts[0]).quality is CutQuality.WEAK
    g = AncestryGraph(w)
    assert g.founders("ret") == g.founders(coin)
    assert g.ancestors("ret") == g.lineage(coin)
    for profile in BUILTIN_PROFILES.values():
        engine = AnonsetEngine(g, profile)
        assert engine.anonsets("ret") == pytest.approx(engine.anonsets(coin))


@pytest.mark.parametrize(("wallet", "coin"), COINS)
def test_a_strong_cut_keeps_the_founders_and_starts_at_one(
    wallet: Wallet, coin: str
) -> None:
    amount = wallet.outputs()[coin][1].amount
    w = cut(wallet, coin, 2000, max(amount // 2, 1))
    assert status(w, w.cuts[0]).quality is CutQuality.STRONG
    g = AncestryGraph(w)
    # A revelation does not pass a strong cut.
    kept = frozenset(f for f in g.founders(coin) if not is_revelation_founder(f))
    assert g.founders("ret") == kept
    assert g.ancestors("ret") == frozenset()
    assert g.linked_founders("ret") == frozenset()
    engine = AnonsetEngine(g, BUILTIN_PROFILES["standard"])
    assert set(engine.anonsets("ret").values()) == {1.0}


@pytest.mark.parametrize(("wallet", "coin"), COINS)
def test_spending_a_weak_return_warns_as_spending_what_was_sent(
    wallet: Wallet, coin: str
) -> None:
    """Exit criterion of the cut plan: a weak cut never gives fewer warnings
    than not cutting (R7 included: the payee of a change still knows it)."""
    amount = wallet.outputs()[coin][1].amount
    w = cut(wallet, coin, 5, amount)
    for profile in BUILTIN_PROFILES.values():
        before = evaluate_spend(wallet, [coin], profile)
        after = evaluate_spend(w, ["ret"], profile, lang="en")
        assert after.verdict == before.verdict
        assert after.rules == before.rules
        assert after.bits == pytest.approx(before.bits)
        if "R7" in after.rules:
            assert any(f"weak roundtrip of {coin}" in e for e in after.explanations)
