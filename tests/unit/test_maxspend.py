"""Max sendable amount on concrete wallets."""

from __future__ import annotations

from dataclasses import replace

from scenario_loader import SCENARIO_DIR, load_scenario

from thegreycow.core.model.domain import FounderClass, Wallet
from thegreycow.core.model.edit import add_deposit, add_round
from thegreycow.core.privacy.params import STANDARD, STRICT
from thegreycow.core.select.maxspend import max_spend


def test_groups_split_the_wallet() -> None:
    """KYC and F2F cannot go together (R1): the max is the larger group."""
    w = Wallet(founders={}, transactions=())
    a = add_deposit(w, 500_000, FounderClass.KYC, "Kraken")
    b = add_deposit(a.wallet, 300_000, FounderClass.F2F_ANON)
    c = add_deposit(b.wallet, 400_000, FounderClass.F2F_ANON)
    got = max_spend(c.wallet, STANDARD, 1.0)
    assert got.no_block is not None
    assert set(got.no_block.coins) == {b.outputs[0], c.outputs[0]}
    assert got.no_block.amount == 700_000 - got.no_block.fee


def test_strict_inputs_limit_and_serious_warnings() -> None:
    w = Wallet(founders={}, transactions=())
    coins: list[str] = []
    for _ in range(5):
        e = add_deposit(w, 100_000, FounderClass.F2F_ANON)
        w, coins = e.wallet, [*coins, e.outputs[0]]
    assert len(max_spend(w, STANDARD, 1.0).no_block.coins) == 5  # type: ignore[union-attr]
    strict = max_spend(w, STRICT, 1.0).no_block
    assert strict is not None and len(strict.coins) == STRICT.max_inputs == 3


def test_sisters_without_a_serious_warning() -> None:
    """Two sisters of a round together are Aviso fuerte (R4): the second
    answer takes only one of them."""
    w = Wallet(founders={}, transactions=())
    d = add_deposit(w, 300_000, FounderClass.F2F_ANON)
    r = add_round(
        d.wallet,
        d.outputs,
        denomination=100_000,
        own_outputs=2,
        k=100,
        foreign_inputs=90,
    )
    got = max_spend(r.wallet, STANDARD, 1.0)
    sisters = set(r.outputs[:2])
    assert got.no_block is not None and got.no_serious is not None
    assert got.no_serious.amount < got.no_block.amount
    assert len(sisters & set(got.no_serious.coins)) <= 1


def test_received_unconfirmed_coins_wait() -> None:
    sc = load_scenario(SCENARIO_DIR / "E01.yaml")
    wallet = sc.wallet_file.wallet
    synced = replace(wallet, tip_height=500)  # a synced wallet: heights mean something
    got = max_spend(synced, STANDARD, 1.0)
    assert got.no_block is None
    assert got.waiting == tuple(synced.unspent())
    assert got.total == sum(synced.outputs()[c][1].amount for c in synced.unspent())
    assert got.spendable == 0
    # In a wallet file heights are optional: nothing waits nor is marked.
    plain = max_spend(wallet, STANDARD, 1.0)
    assert plain.waiting == () and plain.no_block is not None
    assert plain.no_block.unconfirmed == ()


def test_dust_is_not_sendable() -> None:
    w = add_deposit(Wallet(founders={}, transactions=()), 300, FounderClass.F2F_ANON)
    assert max_spend(w.wallet, STANDARD, 1.0).no_block is None
