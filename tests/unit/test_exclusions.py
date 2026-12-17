"""Exclusion advice before a coinjoin round."""

from __future__ import annotations

import json
import shlex
from dataclasses import replace
from pathlib import Path

import pytest

from thegreycow.core.model.domain import FounderClass, Group, Wallet
from thegreycow.core.model.edit import add_deposit, add_round
from thegreycow.core.privacy.evaluate import evaluate_coinjoin
from thegreycow.core.privacy.exclusions import WAIT, exclusions, outpoint
from thegreycow.core.privacy.params import ECONOMY, STANDARD, STRICT, custom_profile
from thegreycow.wallet_file import load
from thegreycow.wasabi_rpc import curl_lines, exclude_payload

ROOT = Path(__file__).resolve().parents[2]
VARIED = ROOT / "examples" / "cartera-variada.yaml"


def rules(advice: object) -> dict[str, str]:
    return {e.coin: e.rule for e in advice.excluded}  # type: ignore[attr-defined]


def test_the_most_sensitive_group_gets_the_round() -> None:
    """The cash group has more unmixed sats, but Kraken's money goes first."""
    wf = load(VARIED)
    advice = exclusions(wf.wallet, STANDARD)
    assert advice.group is Group.IDENTIFIED and not advice.chosen
    assert set(advice.keep_soft) == {"d3:0", "cj1:1", "p1:1"}
    got = rules(advice)
    assert got["d12:0"] == "R0"
    assert got["d4:0"] == "R1" and got["d5:0"] == "R1"
    # cj1:0 is mature in Standard: it leaves and its change gets the round.
    assert got["cj1:0"] == "R2"


def test_an_unripe_mixed_coin_keeps_the_round_from_its_change() -> None:
    wf = load(VARIED)
    advice = exclusions(wf.wallet, STRICT)
    got = rules(advice)
    assert got["cj1:1"] == "R2"
    assert "cj1:0" in advice.keep


def test_a_chosen_group_and_a_mature_remix() -> None:
    """Ana's remix (cj3:0) is mature; her first round's change (cj2:1) is
    not: the remix leaves and the change gets the round."""
    wf = load(VARIED)
    advice = exclusions(wf.wallet, STANDARD, group=Group.UNTRACED)
    assert advice.group is Group.UNTRACED and advice.chosen
    got = rules(advice)
    assert got["cj3:0"] == "R2"
    assert "cj2:1" in advice.keep_soft
    assert "sin rastro" in next(e for e in advice.hard if e.rule == "R1").reason


def test_the_soft_reason_for_a_mature_coin() -> None:
    w = Wallet(founders={}, transactions=())
    d = add_deposit(w, 400_000, FounderClass.KYC, "Kraken")
    mixed = add_round(
        d.wallet,
        d.outputs,
        denomination=400_000,
        own_outputs=1,
        k=60,
        foreign_inputs=200,
        fee=0,
    )
    fresh = add_deposit(mixed.wallet, 300_000, FounderClass.KYC, "Kraken")
    advice = exclusions(fresh.wallet, STANDARD)
    (soft,) = advice.soft
    assert soft.coin == mixed.outputs[0] and not soft.hard
    assert soft.rule == "mature" and "recomendado" in soft.reason
    assert soft.coin in advice.keep and soft.coin not in advice.keep_soft
    assert advice.keep_soft == tuple(fresh.outputs)


def test_what_stays_never_breaks_a_coinjoin_rule() -> None:
    wf = load(VARIED)
    for profile in (STANDARD, STRICT):
        for group in (None, *Group):
            advice = exclusions(wf.wallet, profile, group=group)
            if advice.keep:
                report = evaluate_coinjoin(wf.wallet, advice.keep, profile)
                assert not report.rules & {"R0", "R1", "R2"}


def test_a_group_with_nothing_to_mix_gives_way() -> None:
    """Kraken's only coin is mature: the round goes to the cash."""
    w = Wallet(founders={}, transactions=())
    d = add_deposit(w, 400_000, FounderClass.KYC, "Kraken")
    r = add_round(
        d.wallet,
        d.outputs,
        denomination=400_000,
        own_outputs=1,
        k=60,
        foreign_inputs=200,
        fee=0,
    )
    w = r.wallet
    for value in (200_000, 300_000):
        w = add_deposit(w, value, FounderClass.F2F_ANON).wallet
    advice = exclusions(w, STANDARD)
    assert advice.group is Group.UNTRACED


def test_only_the_coins_asked_for() -> None:
    wf = load(VARIED)
    advice = exclusions(wf.wallet, STANDARD, coins=["d5:0", "d6:0", "d3:0"])
    assert {e.coin for e in advice.excluded} | set(advice.keep) == {
        "d5:0",
        "d6:0",
        "d3:0",
    }


def test_rpc_calls_have_wasabi_format() -> None:
    payload = exclude_payload("ab" * 32, 3)
    assert payload["method"] == "excludefromcoinjoin"
    assert payload["params"] == ["ab" * 32, 3, True]
    (line,) = curl_lines([("ab" * 32, 3)], "alice", 37129)
    words = shlex.split(line)
    assert words[:3] == ["curl", "-s", "--data-binary"]
    assert json.loads(words[3]) == payload
    assert words[4] == "http://127.0.0.1:37129/alice"
    assert "<cartera>" in curl_lines([("ab" * 32, 3)])[0]


def test_outpoint_of_a_scenario_coin() -> None:
    wf = load(VARIED)
    assert outpoint(wf.wallet, "cj1:1") == ("cj1", 1)


def test_the_varied_wallet_has_soft_ones() -> None:
    """cj4:0 (Kraken) and cj5:0 (cash) went through a round alone: mature in
    Standard, so leaving them out is advised; in Strict they still need
    rounds, so they go in."""
    wf = load(VARIED)
    for group, coin, other in (
        (None, "cj4:0", "cj5:0"),
        (Group.UNTRACED, "cj5:0", "cj4:0"),
    ):
        standard = exclusions(wf.wallet, STANDARD, group=group)
        assert [e.coin for e in standard.soft] == [coin]
        assert coin in standard.keep and coin not in standard.keep_soft
        assert rules(standard)[other] == "R1"
        strict = exclusions(wf.wallet, STRICT, group=group)
        assert strict.soft == () and coin in strict.keep_soft


# The wait of a lone coin


def _at(wallet: Wallet, heights: dict[str, int], tip: int | None) -> Wallet:
    txs = tuple(
        replace(t, height=heights.get(t.id, t.height)) for t in wallet.transactions
    )
    return replace(wallet, transactions=txs, tip_height=tip)


def _lone(tip: int | None, confirmed: int = 1_000) -> tuple[Wallet, str]:
    d = add_deposit(Wallet(founders={}, transactions=()), 400_000, FounderClass.KYC)
    return _at(d.wallet, {d.tx: confirmed}, tip), d.outputs[0]


def test_a_lone_coin_waits_up_to_its_profile_limit() -> None:
    """Default waits a week, Maximum privacy an hour."""
    for profile, limit, text in (
        (STANDARD, 1_008, "1.008 bloques"),
        (STRICT, 6, "6 bloques"),
    ):
        wallet, coin = _lone(tip=1_000 + limit - 1)
        advice = exclusions(wallet, profile)
        assert rules(advice) == {coin: WAIT}
        assert coin in advice.keep and coin not in advice.keep_soft
        assert text in advice.soft[0].reason
        wallet, coin = _lone(tip=1_000 + limit)
        assert exclusions(wallet, profile).keep_soft == (coin,)


def test_economy_waits_until_another_one_comes() -> None:
    wallet, coin = _lone(tip=60_000)
    advice = exclusions(wallet, ECONOMY)
    assert rules(advice) == {coin: WAIT}
    assert "espera a que llegue otra" in advice.soft[0].reason
    # Without heights too: there is nothing to count.
    wallet, coin = _lone(tip=None)
    assert rules(exclusions(wallet, ECONOMY)) == {coin: WAIT}


def test_two_coins_of_the_group_go_in_together() -> None:
    wallet, first = _lone(tip=1_010)
    second = add_deposit(wallet, 300_000, FounderClass.KYC)
    both = _at(second.wallet, {second.tx: 1_010}, 1_010)
    for profile in (STANDARD, ECONOMY):
        advice = exclusions(both, profile)
        assert advice.soft == ()
        assert set(advice.keep_soft) == {first, second.outputs[0]}


def test_no_wait_without_heights_or_with_zero() -> None:
    wallet, coin = _lone(tip=None)
    assert exclusions(wallet, STANDARD).keep_soft == (coin,)
    wallet, coin = _lone(tip=1_001)
    no_wait = custom_profile("no-wait", STANDARD, {"solo_wait_blocks": 0})
    assert exclusions(wallet, no_wait).keep_soft == (coin,)
    # The height of the moment can be given instead of the wallet's tip.
    assert rules(exclusions(wallet, STANDARD, height=1_500)) == {coin: WAIT}
    assert exclusions(wallet, STANDARD, height=2_100).keep_soft == (coin,)


def test_a_coin_of_another_group_is_no_company() -> None:
    wallet, coin = _lone(tip=1_010)
    cash = add_deposit(wallet, 300_000, FounderClass.F2F_ANON)
    both = _at(cash.wallet, {cash.tx: 1_010}, 1_010)
    got = rules(exclusions(both, STANDARD))
    assert got == {coin: WAIT, cash.outputs[0]: "R1"}


def test_the_wait_limit_is_a_setting() -> None:
    assert (
        custom_profile("x", STANDARD, {"solo_wait_blocks": None}).solo_wait_blocks
        is None
    )
    with pytest.raises(ValueError):
        custom_profile("x", STANDARD, {"solo_wait_blocks": -1})


def test_the_origin_column_shows_the_class_instead_of_a_txid() -> None:
    """A synced deposit's founder is its txid: the column shows the class it
    was labelled with. Names and a scenario's short ids stay as they are."""
    from thegreycow.core.model.domain import Founder
    from thegreycow.core.presentation.text import _column_name

    txid = "6e" * 32
    assert _column_name(Founder(txid, FounderClass.F2F_ANON)) == "F2F-anon"
    assert _column_name(Founder(txid, FounderClass.KYC, "Kraken")) == "Kraken"
    assert _column_name(Founder("f1", FounderClass.F2F_ANON)) == "f1"
