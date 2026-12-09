"""Cases worked out by hand for the measures of the presentation. Each one
says what must come out before any sweep is run."""

from __future__ import annotations

from dataclasses import replace

import pytest
from tgcsim.behavior import Destination, Payment, Year
from tgcsim.chain import found_change, is_round, view
from tgcsim.policies import POLICIES, profile_for
from tgcsim.provenance import held, provenance
from tgcsim.scenario import CENTRAL
from tgcsim.world import Days, Policy, World, new_world, simulate

from thegreycow.core import (
    Cut,
    CutKind,
    CutQuality,
    FounderClass,
    Wallet,
    WeakReason,
    add_consolidation,
    add_deposit,
    add_payment,
    add_round,
    cut_status,
    plan_cuts,
)

KYC = FounderClass.KYC
CASH = FounderClass.F2F_ANON
DENOM = 100_000


def _wallet(*deposits: tuple[int, FounderClass]) -> tuple[Wallet, list[str]]:
    w = Wallet(founders={}, transactions=())
    coins = []
    for amount, cls in deposits:
        provider = "exchange" if cls is KYC else None
        edit = add_deposit(w, amount, cls, provider)
        w = edit.wallet
        coins.append(edit.outputs[0])
    return w, coins


def _linked_cash(w: Wallet, scripts: dict[str, tuple[str, str]]) -> float:
    """Share of the cash deposited that ends in a cluster with a name."""
    v = view(w, scripts)
    mix = provenance(w)
    cash = [c for c in mix if mix[c].get("cash") and c.startswith("d")]
    total = sum(mix[c]["cash"] for c in cash)
    return sum(mix[c]["cash"] for c in cash if v.identified(c)) / total


# Provenance


def test_a_round_splits_its_outputs_by_the_amount_each_group_put_in() -> None:
    w, (k, c) = _wallet((60_000, KYC), (40_000, CASH))
    edit = add_round(
        w, [k, c], denomination=50_000, own_outputs=1, k=10, foreign_inputs=100, fee=0
    )
    mix = provenance(edit.wallet)
    out = edit.outputs[0]
    assert mix[out] == pytest.approx({"KYC": 30_000, "cash": 20_000})


def test_the_fee_and_the_payment_leave_each_group_in_proportion() -> None:
    w, (k, c) = _wallet((75_000, KYC), (25_000, CASH))
    edit = add_payment(w, [k, c], 60_000, fee=1_000, address="shop")
    change = edit.outputs[0]
    mix = provenance(edit.wallet)
    assert mix[change] == pytest.approx({"KYC": 29_250, "cash": 9_750})
    assert held(edit.wallet, mix) == pytest.approx({"KYC": 29_250, "cash": 9_750})


def test_a_cut_return_carries_what_was_sent() -> None:
    w, (k, c) = _wallet((80_000, KYC), (20_000, CASH))
    merged = add_consolidation(w, [k, c], fee=0)
    sent = merged.outputs[0]
    out = add_payment(merged.wallet, [sent], 99_000, fee=1_000, address="service")
    back = add_deposit(out.wallet, 49_000, None)
    w2 = back.wallet
    cut = Cut("c1", CutKind.FEDIMINT, sent=(sent,), returns=(back.outputs[0],))
    w2 = Wallet(founders=w2.founders, transactions=w2.transactions, cuts=(cut,))
    mix = provenance(w2)
    assert mix[back.outputs[0]] == pytest.approx({"KYC": 39_200, "cash": 9_800})


# The analyst: the three cases of the proposal


def test_paying_with_kyc_and_cash_together_links_all_the_cash() -> None:
    w, (k, c) = _wallet((300_000, KYC), (300_000, CASH))
    edit = add_payment(w, [k, c], 500_000, fee=1_000, address="shop")
    scripts = {edit.tx: ("p2wpkh", "p2wpkh")}
    assert _linked_cash(edit.wallet, scripts) == 1.0


def test_paying_with_each_group_apart_links_none_of_the_cash() -> None:
    w, (k, c) = _wallet((300_000, KYC), (300_000, CASH))
    first = add_payment(w, [k], 200_000, fee=1_000, address="kyc")
    second = add_payment(first.wallet, [c], 200_000, fee=1_000, address="shop")
    scripts = {first.tx: ("p2wpkh", "p2wpkh"), second.tx: ("p2wpkh", "p2wpkh")}
    assert _linked_cash(second.wallet, scripts) == 0.0


def test_a_round_is_undone_only_when_every_own_output_is_spent_together() -> None:
    w, (k, c) = _wallet((100_000, KYC), (100_000, CASH))
    mixed = add_round(
        w, [k, c], denomination=DENOM, own_outputs=2, k=10, foreign_inputs=100, fee=0
    )
    a, b = mixed.outputs
    assert len(mixed.outputs) == 2  # no change: two equal outputs
    one = add_consolidation(mixed.wallet, [a], fee=0)
    assert _linked_cash(one.wallet, {}) == 0.0
    both = add_consolidation(mixed.wallet, [a, b], fee=0)
    assert _linked_cash(both.wallet, {}) == 1.0


def test_the_change_of_a_round_is_not_tied_to_its_inputs() -> None:
    w, (k, c) = _wallet((150_000, KYC), (100_000, CASH))
    mixed = add_round(
        w, [k, c], denomination=DENOM, own_outputs=2, k=10, foreign_inputs=100, fee=0
    )
    change = mixed.outputs[2]
    spend = add_payment(mixed.wallet, [change], 40_000, fee=1_000, address="kyc")
    assert _linked_cash(spend.wallet, {spend.tx: ("p2wpkh", "p2wpkh")}) == 0.0


# Change detection


def _payment(pay: int = 123_456) -> tuple[Wallet, str]:
    w, (k,) = _wallet((1_000_000, KYC))
    edit = add_payment(w, [k], pay, fee=1_000, address="shop")
    return edit.wallet, edit.tx


@pytest.mark.parametrize(
    ("inputs", "pay", "change", "found"),
    [
        (["p2tr"], "p2wpkh", "p2tr", True),  # Wasabi's Taproot change
        (["p2tr"], "p2wpkh", "p2wpkh", False),  # TheGreyCow: the payment's type
        (["p2tr"], "p2tr", "p2wpkh", False),  # the rule points at the payment
        (["p2tr", "p2wpkh"], "p2wpkh", "p2tr", False),  # mixed inputs: no rule
    ],
)
def test_script_type_rule(
    inputs: list[str], pay: str, change: str, found: bool
) -> None:
    w, tx_id = _payment()
    tx = next(t for t in w.transactions if t.id == tx_id)
    assert found_change(tx, inputs, pay, change) is found


def test_round_amount_rule() -> None:
    w, tx_id = _payment(pay=300_000)
    tx = next(t for t in w.transactions if t.id == tx_id)
    assert is_round(300_000)
    assert found_change(tx, ["p2wpkh"], "p2wpkh", "p2wpkh")
    w, tx_id = _payment(pay=300_001)
    tx = next(t for t in w.transactions if t.id == tx_id)
    assert not found_change(tx, ["p2wpkh"], "p2wpkh", "p2wpkh")


def test_a_found_change_carries_the_identity_to_its_later_spends() -> None:
    w, (k, c) = _wallet((500_000, KYC), (100_000, CASH))
    pay = add_payment(w, [k], 200_001, fee=1_000, address="shop")
    change = pay.outputs[0]
    later = add_payment(pay.wallet, [change, c], 350_001, fee=1_000, address="p2p")
    # The deposit is SegWit v0: a Taproot payment leaves the change alone in
    # the inputs' type.
    found = {pay.tx: ("p2tr", "p2wpkh"), later.tx: ("p2wpkh", "p2wpkh")}
    assert _linked_cash(later.wallet, found) == 1.0
    # With the change in the payment's type no rule finds it, and the cash
    # deposit only meets an anonymous change.
    hidden = {pay.tx: ("p2wpkh", "p2wpkh"), later.tx: ("p2wpkh", "p2wpkh")}
    assert _linked_cash(later.wallet, hidden) == 0.0


# Trail cuts (measure 4)


def _cut_world(
    deposit: int, denom: int, policy: str = "tgc_cut"
) -> tuple[World, Policy]:
    sc = replace(CENTRAL, target=10)
    pol = POLICIES[policy]
    w = new_world(sc, pol, profile_for(10, policy), 1)
    w.deposit(deposit, KYC.value)
    w.height = 100
    assert w.mix([w.unspent()[0]], [denom])
    return w, pol


def _live(w: World, pol: Policy, payment: Payment, days: int = 40) -> None:
    year = Days(Year((), (payment,), frozenset()))
    for d in range(days):
        year.morning(w, d)
        year.evening(w, pol, d)


def test_a_blocked_payment_is_made_with_what_the_cut_brings_back() -> None:
    w, pol = _cut_world(401_000, DENOM)
    sisters = w.unspent()
    assert len(sisters) == 4
    _live(w, pol, Payment(3, 390_000, Destination.SHOP, False))
    log = w.log
    assert (log.payments_blocked, log.cuts, log.payments_after_cut) == (1, 1, 1)
    assert 7 <= log.payment_waits[0] <= 14
    (cut,) = w.wallet.cuts
    assert set(cut.sent) == set(sisters)
    assert cut_status(w.wallet, cut).quality is CutQuality.STRONG
    # Fedimint's default fee, 0.5 % of what reaches the service.
    sent = 4 * DENOM - log.fee_cut_mining
    assert log.fee_cut_service == pytest.approx(0.005 * sent, abs=4)
    payment = w.wallet.transactions[-1]
    assert set(payment.inputs) == set(cut.returns)


def test_without_cuts_the_same_payment_stays_blocked() -> None:
    w, pol = _cut_world(401_000, DENOM, policy="tgc")
    _live(w, pol, Payment(3, 390_000, Destination.SHOP, False))
    assert (w.log.payments_blocked, w.log.cuts, w.log.payments_done) == (1, 0, 0)


def test_coins_under_the_minimum_are_not_cut() -> None:
    w, pol = _cut_world(121_000, 20_000)
    assert all(w.amount(c) < 50_000 for c in w.unspent())
    _live(w, pol, Payment(3, 90_000, Destination.SHOP, False))
    assert (w.log.payments_blocked, w.log.cuts) == (1, 0)
    assert not w.waiting


def test_a_return_before_the_wait_makes_a_weak_cut() -> None:
    w, _ = _cut_world(401_000, DENOM)
    plans = plan_cuts(w.wallet, w.profile, 390_000, 2.0, CutKind.FEDIMINT)
    w.cut(plans[0].legs, plans[0].kind)
    (cut_id, amount), *_ = w.returns.pop(min(w.returns))
    w.cut_return(cut_id, amount)
    (cut,) = w.wallet.cuts
    status = cut_status(w.wallet, cut)
    assert status.quality is CutQuality.WEAK
    assert WeakReason.SOON in status.reasons


def test_a_payment_beyond_the_coins_is_unfunded_not_blocked() -> None:
    w, pol = _cut_world(401_000, DENOM)
    _live(w, pol, Payment(3, 500_000, Destination.SHOP, False), days=5)
    assert (w.log.payments_unfunded, w.log.payments_blocked) == (1, 0)


def test_the_variant_with_cuts_lives_the_same_rounds() -> None:
    sc = replace(CENTRAL, weeks=6)
    for base, cut in (("tgc", "tgc_cut"), ("tgc_ws", "tgc_ws_cut")):
        a = simulate(sc, POLICIES[base], profile_for(10, base), 3).world
        b = simulate(sc, POLICIES[cut], profile_for(10, cut), 3).world
        if b.log.cuts == 0:
            assert a.wallet.transactions == b.wallet.transactions
        assert a.log.rounds > 0


# Cost at the same real privacy


def _private(w: Wallet, coin: str, rounds: int) -> tuple[Wallet, str]:
    for _ in range(rounds):
        edit = add_round(
            w, [coin], denomination=DENOM, own_outputs=1, k=30, foreign_inputs=100
        )
        w, coin = edit.wallet, edit.outputs[0]
    return w, coin


def test_a_private_coin_in_the_round_does_not_raise_the_real_anonset() -> None:
    from tgcsim.video import spent_privacy

    w, (old, new) = _wallet((DENOM, KYC), (DENOM, KYC))
    w, old = _private(w, old, 3)
    alone = add_round(
        w, [new], denomination=DENOM, own_outputs=1, k=10, foreign_inputs=100
    )
    padded = add_round(
        w, [new, old], denomination=DENOM, own_outputs=2, k=10, foreign_inputs=100
    )
    pay_alone = add_payment(
        alone.wallet, [alone.outputs[0]], 50_000, fee=500, address="shop"
    )
    pay_padded = add_payment(
        padded.wallet, [padded.outputs[0]], 50_000, fee=500, address="shop"
    )
    a = spent_privacy(pay_alone.wallet, [pay_alone.tx])
    b = spent_privacy(pay_padded.wallet, [pay_padded.tx])
    # Two own outputs of ten share the round's gain: the padded coin is no
    # more private than the lone one, but Wasabi's score says it is.
    assert b["spent_anonset"] <= a["spent_anonset"]
    assert b["spent_wasabi"] > a["spent_wasabi"]


def test_spent_privacy_weights_by_amount_and_counts_the_low_share() -> None:
    from tgcsim.video import spent_privacy

    w, (big, small) = _wallet((3 * DENOM, KYC), (DENOM, KYC))
    w, small = _private(w, small, 2)
    edit = add_payment(w, [big, small], 350_000, fee=1_000, address="shop")
    got = spent_privacy(edit.wallet, [edit.tx])
    assert got["spent_low"] == pytest.approx(0.75)  # the unmixed deposit
    assert got["spent_anonset"] > 1.0


def test_cost_at_interpolates_between_the_targets_around_the_level() -> None:
    from tgcsim.video import cost_at

    curve = [(5, 6.0, 200.0), (6, 8.0, 400.0), (10, 12.0, 800.0)]
    assert cost_at(curve, 7.0) == pytest.approx((300.0, 5.5, False))
    assert cost_at(curve, 10.0) == pytest.approx((600.0, 8.0, False))


def test_cost_at_below_the_curve_is_an_upper_bound() -> None:
    from tgcsim.video import cost_at

    assert cost_at([(5, 6.0, 200.0), (6, 8.0, 400.0)], 5.0) == (200.0, 5.0, True)
    with pytest.raises(ValueError):
        cost_at([(5, 6.0, 200.0), (6, 8.0, 400.0)], 9.0)


def test_equal_privacy_reads_the_other_curve_at_wasabis_level() -> None:
    from tgcsim.video import equal_privacy

    def row(
        policy: str, target: int, seed: int, real: float, fee: float
    ) -> dict[str, object]:
        return {
            "policy": policy,
            "target": target,
            "seed": seed,
            "spent_anonset": real,
            "fee_rounds_per_btc": fee,
        }

    rows = (
        [row("wasabi", 10, s, 7.0, 600.0) for s in (1, 2)]
        + [row("tgc", 5, s, 6.0, 200.0) for s in (1, 2)]
        + [row("tgc", 6, s, 8.0, 400.0) for s in (1, 2)]
    )
    (line,) = equal_privacy(rows, draws=20)
    assert line["tgc_fee_per_btc"] == pytest.approx(300.0)
    assert line["change"] == pytest.approx(-0.5)
    assert line["change_lo"] == pytest.approx(-0.5)
    # Without interpolating: target 6 is the cheapest with at least 7.
    assert line["tgc_chosen_target"] == 6
    assert line["chosen_change"] == pytest.approx(400 / 600 - 1)
