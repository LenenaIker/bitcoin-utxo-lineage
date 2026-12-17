"""Any sequence of assumptions gives a consistent wallet that exports."""

from __future__ import annotations

import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from thegreycow.core.model.domain import FounderClass, Wallet
from thegreycow.core.model.edit import (
    EditError,
    add_consolidation,
    add_deposit,
    add_payment,
    add_round,
)
from thegreycow.wallet_file import WalletFile, dumps, parse, parse_profiles, validate

STEP = st.tuples(
    st.sampled_from(["deposit", "round", "payment", "consolidation"]),
    st.integers(min_value=1, max_value=3),  # how many coins to spend
    st.integers(min_value=1_000, max_value=2_000_000),
    st.sampled_from([None, *FounderClass]),
)


@settings(max_examples=120, deadline=None)
@given(st.lists(STEP, max_size=12))
def test_assumptions_stay_consistent(steps: list[tuple[str, int, int, object]]) -> None:
    wallet = Wallet(founders={}, transactions=())
    for kind, n, amount, cls in steps:
        coins = wallet.unspent()[:n]
        try:
            if kind == "deposit" or not coins:
                edit = add_deposit(wallet, amount, cls)  # type: ignore[arg-type]
            elif kind == "round":
                total = sum(wallet.outputs()[c][1].amount for c in coins)
                den = max(1, total // 3)
                edit = add_round(
                    wallet,
                    coins,
                    denomination=den,
                    own_outputs=2,
                    k=20,
                    foreign_inputs=10,
                    fee=10,
                )
            elif kind == "payment":
                edit = add_payment(wallet, coins, amount, fee=10)
            else:
                edit = add_consolidation(wallet, coins, fee=10)
        except EditError:
            continue
        wallet = edit.wallet
        validate(wallet)
        assert set(edit.outputs) <= set(wallet.unspent())
    wf = WalletFile(wallet=wallet, profiles=parse_profiles({}))
    assert parse(yaml.safe_load(dumps(wf))).wallet == wallet
