"""Properties of the max sendable amount."""

from __future__ import annotations

from dataclasses import replace

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from properties.strategies import wallets
from thegreycow.core.model.domain import (
    ORIGIN_CLASSES,
    Founder,
    FounderClass,
    Output,
    Tx,
    TxType,
)
from thegreycow.core.privacy.params import STANDARD, STRICT
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select.maxspend import MaxResult, exhaustive, max_spend
from thegreycow.wallet_file import WalletFile

SETTINGS = settings(
    max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
PROFILES = st.sampled_from([STANDARD, STRICT])
FEERATES = st.sampled_from([1.0, 5.0, 30.0])


def amount(r: MaxResult | None) -> int:
    return -1 if r is None else r.amount


@SETTINGS
@given(wallets(max_steps=6), PROFILES, FEERATES)
def test_matches_the_exhaustive_search(
    wf: WalletFile, profile: object, feerate: float
) -> None:
    got = max_spend(wf.wallet, profile, feerate)  # type: ignore[arg-type]
    ref = exhaustive(wf.wallet, profile, feerate)  # type: ignore[arg-type]
    assert got.no_block == ref.no_block
    assert got.no_serious == ref.no_serious
    assert got.no_warning == ref.no_warning
    assert got.total == ref.total


@SETTINGS
@given(wallets(max_steps=6), PROFILES, FEERATES)
def test_never_a_block_and_serious_below_no_block(
    wf: WalletFile, profile: object, feerate: float
) -> None:
    got = max_spend(wf.wallet, profile, feerate)  # type: ignore[arg-type]
    for r in (got.no_block, got.no_serious, got.no_warning):
        if r is not None:
            assert r.report.verdict is not Verdict.BLOCK
            assert r.amount == r.gross - r.fee > 0
            assert len(r.coins) <= profile.max_inputs  # type: ignore[attr-defined]
    if got.no_serious is not None:
        assert got.no_serious.report.verdict < Verdict.STRONG_WARNING
    if got.no_warning is not None:
        assert got.no_warning.report.verdict < Verdict.WARNING
    assert amount(got.no_warning) <= amount(got.no_serious) <= amount(got.no_block)
    assert amount(got.no_block) <= got.spendable <= got.total


@SETTINGS
@given(
    wallets(max_steps=6),
    PROFILES,
    st.sampled_from(ORIGIN_CLASSES),
    st.integers(1_000, 3_000_000),
)
def test_a_new_coin_never_lowers_the_max_without_block(
    wf: WalletFile, profile: object, cls: FounderClass, value: int
) -> None:
    before = max_spend(wf.wallet, profile, 5.0)  # type: ignore[arg-type]
    founders = {**wf.wallet.founders, "NEW": Founder("NEW", cls)}
    deposit = Tx("new-rx", TxType.RECEIVE, (), (Output("new", value, True, "NEW"),))
    wallet = replace(
        wf.wallet, founders=founders, transactions=(*wf.wallet.transactions, deposit)
    )
    after = max_spend(wallet, profile, 5.0)  # type: ignore[arg-type]
    assert amount(after.no_block) >= amount(before.no_block)


@SETTINGS
@given(wallets(max_steps=6), PROFILES)
def test_the_genetic_search_never_blocks_nor_beats_the_exact_one(
    wf: WalletFile, profile: object
) -> None:
    ga = max_spend(wf.wallet, profile, 5.0, ga_threshold=-1)  # type: ignore[arg-type]
    ref = exhaustive(wf.wallet, profile, 5.0)  # type: ignore[arg-type]
    assert ga.method == "ga"
    for r in (ga.no_block, ga.no_serious, ga.no_warning):
        assert r is None or r.report.verdict is not Verdict.BLOCK
    assert amount(ga.no_block) <= amount(ref.no_block)
    assert amount(ga.no_serious) <= amount(ref.no_serious)
    assert amount(ga.no_warning) <= amount(ref.no_warning)


@SETTINGS
@given(wallets(max_steps=6), PROFILES)
def test_a_spent_budget_falls_back_to_the_genetic_search(
    wf: WalletFile, profile: object
) -> None:
    """With almost no budget the branch and bound stops early; the genetic
    search finishes the job and keeps what the first found (Session 17: the
    usage simulator ran out of memory without a budget)."""
    import thegreycow.core.select as sel

    ref = exhaustive(wf.wallet, profile, 5.0)  # type: ignore[arg-type]
    old = sel.BNB_BUDGET
    sel.BNB_BUDGET = 0
    try:
        got = max_spend(wf.wallet, profile, 5.0)  # type: ignore[arg-type]
    finally:
        sel.BNB_BUDGET = old
    assert got.method in ("bnb", "bnb+ga")
    for r in (got.no_block, got.no_serious, got.no_warning):
        assert r is None or r.report.verdict is not Verdict.BLOCK
    assert amount(got.no_block) <= amount(ref.no_block)
    assert amount(got.no_warning) <= amount(got.no_serious) <= amount(got.no_block)
