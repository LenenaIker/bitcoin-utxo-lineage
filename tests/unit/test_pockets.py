"""Pockets on concrete wallets and on small graphs."""

from __future__ import annotations

from pathlib import Path

import pytest

from thegreycow.core.model.domain import FounderClass, Wallet
from thegreycow.core.model.edit import add_deposit, add_round
from thegreycow.core.privacy.params import STANDARD, STRICT
from thegreycow.core.privacy.pockets import components, partition, pockets
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select.maxspend import max_spend
from thegreycow.wallet_file import load

ROOT = Path(__file__).resolve().parents[2]
VARIED = ROOT / "examples" / "cartera-variada.yaml"


def pair(a: str, b: str) -> frozenset[str]:
    return frozenset((a, b))


def test_a_path_of_conflicts_needs_two_pockets() -> None:
    """A-B, B-C and C-D conflict: two pockets, {A, C} and {B, D}."""
    hard = {pair("A", "B"), pair("B", "C"), pair("C", "D")}
    groups, exact = partition(list("ABCD"), hard, {})
    assert exact
    assert groups == [["A", "C"], ["B", "D"]]


def test_the_cost_breaks_ties_between_splits() -> None:
    """A conflicts with B; C joins whichever costs less."""
    hard = {pair("A", "B")}
    weight = {pair("A", "C"): 5.0, pair("B", "C"): 1.0}
    groups, _ = partition(["A", "B", "C"], hard, weight)
    assert groups == [["A"], ["B", "C"]]


def test_no_hard_pair_means_one_pocket() -> None:
    weight = {pair(a, b): 1.0 for a in "ABC" for b in "ABC" if a < b}
    assert partition(list("ABC"), set(), weight)[0] == [["A", "B", "C"]]


def test_components_never_share_a_pocket() -> None:
    hard = {pair(a, b) for a in "AB" for b in "XY"}
    assert components(["A", "X", "B", "Y"], hard) == [["A", "B"], ["X", "Y"]]


def test_dsatur_gives_a_valid_split() -> None:
    hard = {pair("A", "B"), pair("B", "C"), pair("C", "D")}
    groups, exact = partition(list("ABCD"), hard, {}, exact_limit=0)
    assert not exact
    assert len(groups) == 2
    for g in groups:
        assert not any(pair(a, b) in hard for a in g for b in g if a < b)


def test_the_varied_wallet() -> None:
    wf = load(VARIED)
    standard = pockets(wf.wallet, STANDARD, 2.0)
    assert len(standard.pockets) == 5
    assert [a.coin for a in standard.apart] == ["d12:0"]
    assert standard.apart[0].rules == frozenset({"R0"})
    strict = pockets(wf.wallet, STRICT, 2.0)
    assert len(strict.pockets) == 4
    apart = {a.coin: a for a in strict.apart}
    assert set(apart) == {"d12:0", "cj1:0", "cj4:0", "cj5:0"}
    for coin in ("cj1:0", "cj4:0", "cj5:0"):
        assert apart[coin].rounds_left == 2
    # The mixed coin and its toxic change never share a pocket (R2), nor do
    # the two outputs of Ana's remix.
    for result in (standard, strict):
        for a, b in (("cj1:0", "cj1:1"), ("cj2:1", "cj3:0")):
            if result.pocket_of(a) is not None:
                assert result.pocket_of(a) != result.pocket_of(b)


@pytest.mark.parametrize("profile", [STANDARD, STRICT])
def test_pockets_of_the_varied_wallet_hold(profile: object) -> None:
    wf = load(VARIED)
    result = pockets(wf.wallet, profile, 2.0)  # type: ignore[arg-type]
    wallet_max = max_spend(wf.wallet, profile, 2.0).no_block  # type: ignore[arg-type]
    assert wallet_max is not None
    seen: list[str] = []
    for p in result.pockets:
        assert p.report.verdict is not Verdict.BLOCK
        assert p.total == sum(wf.wallet.outputs()[c][1].amount for c in p.coins)
        assert len(p.groups) == 1
        assert p.max is not None and p.max.amount <= wallet_max.amount
        assert set(p.max.coins) <= set(p.coins)
        seen += p.coins
    assert len(seen) == len(set(seen))
    assert set(seen) | {a.coin for a in result.apart} == set(wf.wallet.unspent())
    assert [p.total for p in result.pockets] == sorted(
        (p.total for p in result.pockets), reverse=True
    )


def test_a_pocket_larger_than_the_input_limit() -> None:
    """Seven cash deposits make one pocket, but Strict sends three at most."""
    w = Wallet(founders={}, transactions=())
    for value in range(100_000, 800_000, 100_000):
        w = add_deposit(w, value, FounderClass.F2F_ANON).wallet
    w = add_deposit(w, 50_000, FounderClass.KYC, "Kraken").wallet
    result = pockets(w, STRICT, 1.0)
    big = result.pockets[0]
    assert len(big.coins) == 7
    assert big.max is not None and len(big.max.coins) == STRICT.max_inputs


def test_a_round_splits_its_output_from_the_change() -> None:
    w = Wallet(founders={}, transactions=())
    d = add_deposit(w, 400_000, FounderClass.KYC, "Kraken")
    r = add_round(
        d.wallet,
        d.outputs,
        denomination=100_000,
        own_outputs=3,
        k=50,
        foreign_inputs=50,
        fee=1_000,
    )
    result = pockets(r.wallet, STANDARD, 1.0)
    change = r.outputs[-1]
    assert result.pocket_of(change) is not None
    for coin in r.outputs[:-1]:
        place = result.pocket_of(coin)
        assert place is None or place != result.pocket_of(change)
