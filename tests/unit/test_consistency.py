"""Every path that builds a wallet checks it."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from thegreycow.core.model.consistency import WalletError, check_wallet
from thegreycow.core.model.domain import FounderClass, Output, Tx, TxType, Wallet
from thegreycow.core.model.edit import EditError, add_consolidation, add_deposit
from thegreycow.core.model.genome import genome
from thegreycow.core.privacy.params import STANDARD
from thegreycow.store import Store, StoreError
from thegreycow.wallet_file import WalletFileError, parse


def two_deposits() -> Wallet:
    w = add_deposit(Wallet({}, ()), 100_000, FounderClass.KYC, "Kraken").wallet
    return add_deposit(w, 50_000, FounderClass.KYC, "Kraken").wallet


def duplicated(w: Wallet) -> Wallet:
    """The first deposit again, with the same ids."""
    return replace(w, transactions=(*w.transactions, w.transactions[0]))


def test_check_wallet_names_the_problem() -> None:
    w = two_deposits()
    check_wallet(w)
    with pytest.raises(WalletError, match="duplicate output ids: d1:0"):
        check_wallet(duplicated(w))
    spends_later = Tx("x", TxType.NORMAL, ("later",), (Output("y", 1, own=True),))
    later = Tx("t", TxType.RECEIVE, (), (Output("later", 5, own=True),))
    with pytest.raises(WalletError, match="input later is not an earlier own output"):
        check_wallet(replace(w, transactions=(*w.transactions, spends_later, later)))


def test_every_builder_checks() -> None:
    bad = duplicated(two_deposits())
    with pytest.raises(EditError, match="duplicate output ids"):
        add_consolidation(bad, ["d2:0"])
    with pytest.raises(WalletFileError, match="duplicate output ids"):
        parse(_file_with_a_repeated_output())


def test_the_store_refuses_an_inconsistent_wallet() -> None:
    with Store(":memory:") as store, pytest.raises(StoreError, match="duplicate"):
        store.save_wallet(duplicated(two_deposits()))


def test_rounds_that_add_nothing_give_no_estimate() -> None:
    """k = 1 in every round: maturity used to divide by a zero gain."""
    data = {
        "founders": [{"id": "K1", "class": "KYC", "provider": "Kraken"}],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [{"id": "u1", "amount": 100_500, "founder": "K1"}],
            },
            {
                "id": "cj",
                "type": "coinjoin",
                "k": {100_000: 1},
                "foreign_inputs": 5,
                "inputs": ["u1"],
                "outputs": [{"id": "m1", "amount": 100_000}],
            },
        ],
    }
    assert genome(parse(data).wallet, "m1", STANDARD).rounds_left is None


def _file_with_a_repeated_output() -> dict[str, Any]:
    out = {"id": "a", "amount": 1, "founder": "K1"}
    return {
        "founders": [{"id": "K1", "class": "KYC"}],
        "transactions": [
            {"id": "d1", "type": "receive", "outputs": [out]},
            {"id": "d2", "type": "receive", "outputs": [out]},
        ],
    }


def test_a_coinjoin_and_only_a_coinjoin_has_round_data() -> None:
    from thegreycow.core.model.domain import RoundInfo

    w = two_deposits()
    rnd = RoundInfo(k={50_000: 10}, foreign_inputs=9)
    out = Output("m", 50_000, own=True)
    bare = Tx("cj", TxType.COINJOIN, ("d1:0",), (out,))
    with pytest.raises(WalletError, match="cj: a coinjoin needs k"):
        check_wallet(replace(w, transactions=(*w.transactions, bare)))
    normal = Tx("n", TxType.NORMAL, ("d1:0",), (out,), round=rnd)
    with pytest.raises(WalletError, match="n: only a coinjoin has round data"):
        check_wallet(replace(w, transactions=(*w.transactions, normal)))
    ok = Tx("cj", TxType.COINJOIN, ("d1:0",), (out,), round=rnd)
    check_wallet(replace(w, transactions=(*w.transactions, ok)))
