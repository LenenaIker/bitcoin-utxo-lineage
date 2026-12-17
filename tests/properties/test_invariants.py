"""Invariants of the engine on random wallets."""

from __future__ import annotations

from dataclasses import replace

from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from properties.strategies import wallets
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.anonset import OBSERVERS, AnonsetEngine
from thegreycow.core.privacy.cost import privacy_cost
from thegreycow.core.privacy.evaluate import evaluate_coinjoin, evaluate_spend
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.wallet_file import WalletFile, parse

EPS = 1e-9
SETTINGS = settings(
    max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)


def engines(wf: WalletFile) -> list[AnonsetEngine]:
    graph = AncestryGraph(wf.wallet)
    return [AnonsetEngine(graph, p) for p in wf.profiles.values()]


@SETTINGS
@given(wallets())
def test_anonset_is_at_least_one(wf: WalletFile) -> None:
    for e in engines(wf):
        for coin in e.graph.coins():
            assert e.wasabi_anonset(coin) >= 1
            for o in OBSERVERS:
                assert e.anonset(coin, o) >= 1


@SETTINGS
@given(wallets())
def test_round_gain_never_exceeds_foreign_inputs(wf: WalletFile) -> None:
    for e in engines(wf):
        g = e.graph
        for coin in g.coins():
            if not g.is_blind_output(coin):
                continue
            tx = g.created_by(coin)
            assert tx.round is not None
            for o in OBSERVERS:
                start = min(e.anonset(x, o) for x in tx.inputs)
                assert e.anonset(coin, o) <= start + tx.round.foreign_inputs + EPS


# Minimal counterexample found by hypothesis: two rounds of k = 3 with one
# foreign input, which comes back in the second round. A (1 - s) discount on
# the remix penalty made us subtract less than Wasabi (2.3 against 2.0).
PENALTY_COUNTEREXAMPLE = parse(
    {
        "founders": [{"id": "F0", "class": "KYC"}],
        "transactions": [
            {
                "id": "rx",
                "type": "receive",
                "outputs": [{"id": "d1", "amount": 200000, "founder": "F0"}],
            },
            {
                "id": "cj1",
                "type": "coinjoin",
                "k": {100000: 3},
                "foreign_inputs": 1,
                "inputs": ["d1"],
                "outputs": [{"id": "m1", "amount": 100000}],
            },
            {
                "id": "cj2",
                "type": "coinjoin",
                "k": {100000: 3},
                "foreign_inputs": 1,
                "foreign_from": {"cj1": {100000: 1}},
                "inputs": ["m1"],
                "outputs": [{"id": "m2", "amount": 100000}],
            },
        ],
    }
)


@SETTINGS
@example(PENALTY_COUNTEREXAMPLE)
@given(wallets())
def test_worst_observer_never_exceeds_wasabi(wf: WalletFile) -> None:
    """The roadmap invariant, on every coin, for the worst observer.

    Only the worst observer: the chain observer keeps the anonset of a
    payment's change, while Wasabi resets it to 1 (it assumes the payee or
    a change heuristic identifies it). Our recipient observer does the same.
    """
    for e in engines(wf):
        for coin in e.graph.coins():
            worst = min(e.anonset(coin, o) for o in OBSERVERS)
            assert worst <= e.wasabi_anonset(coin) + EPS


@SETTINGS
@given(wallets(), st.data())
def test_adding_a_coin_never_helps(wf: WalletFile, data: st.DataObject) -> None:
    unspent = sorted(wf.wallet.unspent())
    coins = data.draw(
        st.lists(st.sampled_from(unspent), min_size=1, max_size=3, unique=True)
    )
    extra = data.draw(st.sampled_from(unspent))
    bigger = list(dict.fromkeys([*coins, extra]))
    for e in engines(wf):
        for o in OBSERVERS:
            small = e.merged_anonset(coins, o)
            assert e.merged_anonset(bigger, o) <= small + EPS
            assert small <= min(e.anonset(c, o) for c in coins) + EPS
        assert privacy_cost(e, bigger).bits + EPS >= privacy_cost(e, coins).bits


@SETTINGS
@given(wallets(), st.data())
def test_adding_a_coin_never_lowers_the_verdict(
    wf: WalletFile, data: st.DataObject
) -> None:
    """The searches prune on it: a set that blocks is not extended, and the
    maximum drops the answers a set's verdict already reaches."""
    unspent = sorted(wf.wallet.unspent())
    coins = data.draw(
        st.lists(st.sampled_from(unspent), min_size=1, max_size=4, unique=True)
    )
    extra = data.draw(st.sampled_from(unspent))
    bigger = list(dict.fromkeys([*coins, extra]))
    height = data.draw(st.none() | st.integers(0, 500))
    for profile in wf.profiles.values():
        small = evaluate_spend(wf.wallet, coins, profile, height=height)
        large = evaluate_spend(wf.wallet, bigger, profile, height=height)
        assert large.verdict >= small.verdict
        assert large.sats + EPS >= small.sats


@SETTINGS
@given(wallets(), st.data())
def test_price_of_a_bit_never_changes_a_block(
    wf: WalletFile, data: st.DataObject
) -> None:
    unspent = sorted(wf.wallet.unspent())
    coins = data.draw(
        st.lists(st.sampled_from(unspent), min_size=1, max_size=3, unique=True)
    )
    height = data.draw(st.none() | st.integers(0, 500))
    for profile in wf.profiles.values():
        cheap = replace(profile, p_bit=0)
        dear = replace(profile, p_bit=1_000_000)
        a = evaluate_spend(wf.wallet, coins, cheap, height=height)
        b = evaluate_spend(wf.wallet, coins, dear, height=height)
        assert (a.verdict is Verdict.BLOCK) == (b.verdict is Verdict.BLOCK)
        assert a.rules == b.rules
        assert abs(a.bits - b.bits) < EPS


@SETTINGS
@given(wallets(), st.data())
def test_evaluation_is_well_formed(wf: WalletFile, data: st.DataObject) -> None:
    unspent = sorted(wf.wallet.unspent())
    coins = data.draw(
        st.lists(st.sampled_from(unspent), min_size=1, max_size=3, unique=True)
    )
    for profile in wf.profiles.values():
        report = evaluate_spend(wf.wallet, coins, profile, height=1_000)
        assert report.verdict is not Verdict.RECOMMENDATION
        assert report.bits >= 0
        assert all(
            f.rule in report.rules
            for f in report.findings
            if f.verdict > Verdict.PERMIT
        )
        shown = sum(1 for f in report.findings if f.verdict > Verdict.PERMIT)
        assert shown <= len(report.explanations) <= shown + 1

        cj = evaluate_coinjoin(wf.wallet, coins, profile)
        assert cj.verdict in (Verdict.PERMIT, Verdict.RECOMMENDATION)
        assert cj.rules <= {"R0", "R1", "R2"}
