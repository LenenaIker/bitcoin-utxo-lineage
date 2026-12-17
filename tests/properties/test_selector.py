"""Selector properties on random wallets."""

from __future__ import annotations

import itertools
from dataclasses import replace

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from properties.strategies import wallets
from thegreycow.core.model.domain import Output, Tx, TxType
from thegreycow.core.privacy.evaluate import evaluate_spend
from thegreycow.core.privacy.params import STANDARD, STRICT, Profile
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select import Evaluator, Proposal, SpendRequest, select_coins
from thegreycow.wallet_file import WalletFile, parse

SETTINGS = settings(
    max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
PROFILES = st.sampled_from([STANDARD, STRICT])
REQUESTS = st.builds(
    SpendRequest,
    amount=st.integers(10_000, 900_000),
    feerate=st.sampled_from([1.0, 5.0, 20.0]),
)


@st.composite
def many_coins(draw: st.DrawFn) -> WalletFile:
    """6 to 10 deposits of varied amounts from a few founders, some mixed."""
    classes = ["KYC", "KYC", "ID", "P2P-trace", "F2F-anon", "UNK"]
    founders = [
        {"id": f"F{i}", "class": draw(st.sampled_from(classes))} for i in range(3)
    ]
    txs: list[dict[str, object]] = []
    for i in range(draw(st.integers(6, 10))):
        out: dict[str, object] = {
            "id": f"u{i}",
            "amount": draw(st.integers(20, 400)) * 1_000,
            "founder": draw(st.sampled_from(founders))["id"],
        }
        if draw(st.integers(0, 4)) == 0:
            out["address"] = "reused"
        txs.append({"id": f"d{i}", "type": "receive", "height": i, "outputs": [out]})
    for j in range(draw(st.integers(0, 2))):
        coin = f"u{j}"
        txs.append(
            {
                "id": f"cj{j}",
                "type": "coinjoin",
                "height": 50 + j,
                "k": {10_000: draw(st.integers(5, 60))},
                "foreign_inputs": 50,
                "inputs": [coin],
                "outputs": [
                    {"id": f"m{j}a", "amount": 10_000},
                    {"id": f"m{j}b", "amount": 10_000},
                ],
            }
        )
    return parse({"founders": founders, "transactions": txs})


def exhaustive(
    wf: WalletFile, profile: Profile, request: SpendRequest
) -> list[Proposal]:
    ev = Evaluator(wf.wallet, profile, request)
    found = []
    unspent = sorted(wf.wallet.unspent())
    for size in range(1, profile.max_inputs + 1):
        for combo in itertools.combinations(unspent, size):
            if (p := ev.proposal(combo)) is not None:
                found.append(p)
    return sorted(found, key=Proposal.key)


@SETTINGS
@given(st.one_of(wallets(), many_coins()), PROFILES, REQUESTS)
def test_never_proposes_a_block(
    wf: WalletFile, profile: Profile, request: SpendRequest
) -> None:
    for p in select_coins(wf.wallet, profile, request).proposals:
        report = evaluate_spend(wf.wallet, p.coins, profile)
        assert report.verdict is not Verdict.BLOCK
        assert (
            sum(wf.wallet.outputs()[c][1].amount for c in p.coins)
            >= (request.amount + p.fees.fee + p.fees.change) - p.fees.excess
        )
        assert len(p.coins) <= profile.max_inputs


@SETTINGS
@given(st.one_of(wallets(max_steps=7), many_coins()), PROFILES, REQUESTS)
def test_matches_exhaustive_search(
    wf: WalletFile, profile: Profile, request: SpendRequest
) -> None:
    got = [p.key() for p in select_coins(wf.wallet, profile, request).proposals]
    want = [p.key() for p in exhaustive(wf, profile, request)[:3]]
    assert got == want


@SETTINGS
@given(wallets(), PROFILES, REQUESTS, st.data())
def test_genetic_algorithm_proposes_valid_spends(
    wf: WalletFile, profile: Profile, request: SpendRequest, data: st.DataObject
) -> None:
    seed = data.draw(st.integers(0, 3))
    ga = select_coins(wf.wallet, profile, request, ga_threshold=0, seed=seed)
    bnb = select_coins(wf.wallet, profile, request)
    candidates = len(wf.wallet.unspent()) - len(ga.excluded)
    assert ga.method == ("ga" if candidates else "bnb")
    assert bool(ga.proposals) <= bool(bnb.proposals)
    if ga.proposals:
        assert ga.proposals[0].total >= bnb.proposals[0].total - 1e-6
    for p in ga.proposals:
        assert evaluate_spend(wf.wallet, p.coins, profile).verdict is not Verdict.BLOCK


@SETTINGS
@given(wallets(), PROFILES, REQUESTS)
def test_adding_a_coin_never_worsens_the_optimum(
    wf: WalletFile, profile: Profile, request: SpendRequest
) -> None:
    before = select_coins(wf.wallet, profile, request).proposals
    founder = next(iter(wf.wallet.founders))
    extra = Tx(
        id="extra-rx",
        type=TxType.RECEIVE,
        inputs=(),
        outputs=(Output(id="extra", amount=300_000, own=True, founder=founder),),
        height=1,
    )
    bigger = replace(wf.wallet, transactions=(*wf.wallet.transactions, extra))
    after = select_coins(bigger, profile, request).proposals
    if before:
        assert after and after[0].total <= before[0].total + 1e-6


@SETTINGS
@given(many_coins(), PROFILES, REQUESTS, st.data())
def test_an_excluded_coin_is_never_proposed(
    wf: WalletFile, profile: Profile, request: SpendRequest, data: st.DataObject
) -> None:
    """An excluded coin is never proposed, and leaving coins out never finds a
    cheaper option."""
    coins = sorted(wf.wallet.unspent())
    exclude = data.draw(st.sets(st.sampled_from(coins), max_size=3))
    full = select_coins(wf.wallet, profile, request)
    cut = select_coins(wf.wallet, profile, request, exclude=exclude)
    assert cut.left_out == tuple(sorted(exclude))
    for p in cut.proposals:
        assert not set(p.coins) & exclude
    assert not set(cut.excluded) & exclude
    if full.proposals and cut.proposals:
        assert full.proposals[0].total <= cut.proposals[0].total + 1e-6


@SETTINGS
@given(st.one_of(wallets(max_steps=7), many_coins()), PROFILES, REQUESTS)
def test_a_spent_budget_falls_back_to_the_genetic_search(
    wf: WalletFile, profile: Profile, request: SpendRequest
) -> None:
    """With almost no budget the branch and bound stops early and the
    genetic search runs too; the result never blocks and never beats the
    exhaustive one (Session 17)."""
    import thegreycow.core.select as sel

    want = exhaustive(wf, profile, request)[:3]
    old = sel.BNB_BUDGET
    sel.BNB_BUDGET = 0
    try:
        got = select_coins(wf.wallet, profile, request)
    finally:
        sel.BNB_BUDGET = old
    assert got.method in ("bnb", "bnb+ga")
    assert bool(got.proposals) <= bool(want)
    if got.proposals:
        assert got.proposals[0].total >= want[0].total - 1e-6
    for p in got.proposals:
        assert evaluate_spend(wf.wallet, p.coins, profile).verdict is not Verdict.BLOCK
