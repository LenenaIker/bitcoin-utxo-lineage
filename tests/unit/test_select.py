"""Selector on small hand-made wallets."""

from __future__ import annotations

from pathlib import Path

import pytest

from thegreycow.core.model.domain import Wallet
from thegreycow.core.privacy.params import STANDARD, STRICT
from thegreycow.core.select import SelectionError, SpendRequest, select_coins
from thegreycow.core.select.fees import ScriptType
from thegreycow.wallet_file import load, parse


def wallet(*coins: tuple[str, int, str | None]) -> Wallet:
    founders = [
        {"id": "K", "class": "KYC", "provider": "Kraken"},
        {"id": "P", "class": "P2P-trace"},
        {"id": "C", "class": "F2F-anon"},
    ]
    txs = []
    for i, (cid, amount, founder) in enumerate(coins):
        out: dict[str, object] = {"id": cid, "amount": amount}
        if founder:
            out["founder"] = founder
        txs.append({"id": f"d{i}", "type": "receive", "height": i, "outputs": [out]})
    return parse({"founders": founders, "transactions": txs}).wallet


def test_unlabelled_coin_is_excluded_with_r0() -> None:
    w = wallet(("a", 100_000, "K"), ("b", 500_000, None))
    sel = select_coins(w, STANDARD, SpendRequest(50_000, 2))
    assert sel.excluded == {"b": frozenset({"R0"})}
    assert [p.coins for p in sel.proposals] == [("a",)]


def test_groups_are_never_merged() -> None:
    w = wallet(("k", 300_000, "K"), ("p", 300_000, "P"), ("c", 300_000, "C"))
    sel = select_coins(w, STANDARD, SpendRequest(400_000, 2))
    # Every pair crosses groups (R1): nothing pays 400k without merging them.
    assert sel.proposals == ()


def test_best_three_sorted_with_cost_breakdown() -> None:
    w = wallet(
        ("a", 100_000, "K"),
        ("b", 120_000, "K"),
        ("c", 400_000, "K"),
        ("d", 90_000, "K"),
    )
    sel = select_coins(w, STANDARD, SpendRequest(150_000, 3))
    totals = [p.total for p in sel.proposals]
    assert len(sel.proposals) == 3
    assert totals == sorted(totals)
    best = sel.proposals[0]
    assert best.coins == ("c",)  # one coin: no merge, no privacy cost
    assert best.privacy_sats == 0
    assert best.fees.has_change
    assert best.total == best.fees.fee + best.fees.change_cost


def test_max_inputs_of_the_profile() -> None:
    coins = [(f"u{i}", 50_000, "K") for i in range(6)]
    w = wallet(*coins)
    request = SpendRequest(160_000, 1)
    assert select_coins(w, STANDARD, request).proposals
    # Strict allows 3 inputs: 150k is not enough.
    assert select_coins(w, STRICT, request).proposals == ()


def test_amount_must_be_positive() -> None:
    w = wallet(("a", 100_000, "K"))
    with pytest.raises(SelectionError):
        select_coins(w, STANDARD, SpendRequest(0, 1))


def test_change_takes_the_payment_type_when_the_wallet_has_it() -> None:
    w = wallet(("c", 400_000, "K"))
    taproot = "bcrt1p" + "q" * 58
    both = (ScriptType.P2WPKH, ScriptType.P2TR)
    best = select_coins(w, STANDARD, SpendRequest(150_000, 3, taproot, None, both))
    assert best.proposals[0].fees.change_type == ScriptType.P2TR
    only = (ScriptType.P2WPKH,)
    best = select_coins(w, STANDARD, SpendRequest(150_000, 3, taproot, None, only))
    assert best.proposals[0].fees.change_type == ScriptType.P2WPKH


def test_rounds_left_of_coins_excluded_by_r3() -> None:
    wf = load(Path(__file__).parent.parent / "scenarios" / "E03.yaml")
    sel = select_coins(wf.wallet, STRICT, SpendRequest(50_000, 2))
    assert sel.excluded == {"m1": frozenset({"R3"}), "m2": frozenset({"R3"})}
    assert sel.rounds_left == {"m1": 1, "m2": 1}
    assert select_coins(wf.wallet, STANDARD, SpendRequest(50_000, 2)).rounds_left == {}
