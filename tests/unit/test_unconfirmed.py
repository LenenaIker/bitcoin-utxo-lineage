"""E30: unconfirmed coins."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from thegreycow.core.model.domain import Wallet
from thegreycow.core.presentation.text import eval_waiting_line, waiting_lines
from thegreycow.core.privacy.params import BUILTIN_PROFILES, Profile
from thegreycow.core.privacy.pockets import pockets
from thegreycow.core.select import SpendRequest, select_coins
from thegreycow.core.select.maxspend import max_spend
from thegreycow.wallet_file import parse

PROFILES = ["standard", "strict", "economy"]
FEERATE = 1.0
TIP = 200


def e30_data() -> dict[str, Any]:
    """The wallet of E30: C1 confirmed, R1 received unconfirmed, ch our own
    unconfirmed change of a confirmed deposit, ch2 our own unconfirmed change
    of a coin received with R1, and pj1 the change of a sent payjoin."""

    def deposit(tid: str, height: int | None, *outs: tuple[str, int, str]) -> Any:
        tx: dict[str, Any] = {
            "id": tid,
            "type": "receive",
            "outputs": [{"id": o, "amount": a, "founder": f} for o, a, f in outs],
        }
        if height is not None:
            tx["height"] = height
        return tx

    return {
        # The recipients of the three payments, declared, so that the change
        # stays in its group; undeclared they are UNK and their change is identified.
        "founders": [{"id": f"F{i}", "class": "F2F-anon"} for i in range(5)]
        + [{"id": f"{t}:payee", "class": "F2F-anon"} for t in ("pay", "s2", "pj")],
        "tip_height": TIP,
        "transactions": [
            deposit("d0", 100, ("d0c", 600_000, "F0")),
            deposit("c1", 101, ("C1", 1_000_000, "F1")),
            deposit("d3", 102, ("d3c", 300_000, "F3")),
            {
                "id": "pay",
                "type": "normal",
                "inputs": ["d0c"],
                "outputs": [
                    {"id": "shop", "amount": 100_000, "own": False},
                    {"id": "ch", "amount": 490_000},
                ],
            },
            deposit("r", None, ("R1", 500_000, "F2"), ("r2", 200_000, "F4")),
            {
                "id": "s2",
                "type": "normal",
                "inputs": ["r2"],
                "outputs": [
                    {"id": "other", "amount": 40_000, "own": False},
                    {"id": "ch2", "amount": 150_000},
                ],
            },
            {
                "id": "pj",
                "type": "payjoin",
                "inputs": ["d3c"],
                "outputs": [
                    {"id": "payee", "amount": 410_000, "own": False},
                    {"id": "pj1", "amount": 190_000},
                ],
            },
        ],
    }


def e30() -> Wallet:
    return parse(e30_data()).wallet


def profile(name: str) -> Profile:
    return BUILTIN_PROFILES[name]


def send(wallet: Wallet, name: str, amount: int, exclude: tuple[str, ...] = ()) -> Any:
    request = SpendRequest(amount=amount, feerate=FEERATE, height=TIP)
    return select_coins(wallet, profile(name), request, exclude=exclude)


def test_what_waits() -> None:
    assert e30().waiting_confirmation() == ["R1", "ch2", "pj1"]


def test_without_the_tip_nothing_waits() -> None:
    assert replace(e30(), tip_height=None).waiting_confirmation() == []


@pytest.mark.parametrize("name", PROFILES)
def test_a_max(name: str) -> None:
    got = max_spend(e30(), profile(name), FEERATE, height=TIP)
    assert got.no_block is not None
    assert set(got.no_block.coins) == {"C1", "ch"}
    assert got.no_block.unconfirmed == ("ch",)
    assert got.waiting == ("R1", "ch2", "pj1")
    assert got.total == 1_000_000 + 490_000 + 500_000 + 150_000 + 190_000
    assert got.spendable == 1_490_000


@pytest.mark.parametrize("name", PROFILES)
def test_b_confirmed_coins_first(name: str) -> None:
    got = send(e30(), name, 900_000)
    assert got.proposals
    assert all(p.coins == ("C1",) and p.unconfirmed == () for p in got.proposals)
    assert got.waiting == ("R1", "ch2", "pj1")


@pytest.mark.parametrize("name", PROFILES)
def test_c_own_change_when_confirmed_coins_do_not_pay(name: str) -> None:
    got = send(e30(), name, 1_200_000)
    assert [p.coins for p in got.proposals] == [("C1", "ch")]
    assert got.proposals[0].unconfirmed == ("ch",)


@pytest.mark.parametrize("name", PROFILES)
def test_d_what_waits_would_pay(name: str) -> None:
    got = send(e30(), name, 1_600_000)
    assert got.proposals == ()
    assert got.waiting_could_pay == 840_000
    lines = waiting_lines(got.waiting, got.waiting_could_pay, "es")
    assert lines == [
        "Sin usar hasta que se confirmen: R1, ch2, pj1 (recibidas de otros o de"
        " una transacción con entradas ajenas).",
        "Con 840.000 sats más que esperan su primera confirmación se podría pagar.",
    ]


def test_d_nothing_said_when_waiting_would_not_pay() -> None:
    assert send(e30(), "standard", 5_000_000).waiting_could_pay is None


@pytest.mark.parametrize("name", PROFILES)
def test_e_user_choice_and_policy_apart(name: str) -> None:
    got = send(e30(), name, 400_000, exclude=("C1",))
    assert [p.coins for p in got.proposals] == [("ch",)]
    assert got.proposals[0].unconfirmed == ("ch",)
    assert got.left_out == ("C1",)
    assert got.waiting == ("R1", "ch2", "pj1")


def test_a_coin_in_both_lines_is_only_in_the_users() -> None:
    got = send(e30(), "standard", 400_000, exclude=("C1", "R1"))
    assert got.left_out == ("C1", "R1")
    assert got.waiting == ("ch2", "pj1")


def test_f_after_a_confirmation() -> None:
    data = e30_data()
    data["transactions"][4]["height"] = TIP
    wallet = parse(data).wallet
    assert wallet.waiting_confirmation() == ["pj1"]
    got = max_spend(wallet, profile("standard"), FEERATE, height=TIP)
    assert got.waiting == ("pj1",)
    assert got.no_block is not None and "R1" in got.no_block.coins
    assert set(got.no_block.unconfirmed) <= {"ch", "ch2"}


def test_change_of_a_pending_coinjoin_candidate_waits() -> None:
    wallet = replace(e30(), pending_coinjoins=frozenset({"pay"}))
    assert wallet.waiting_confirmation() == ["ch", "R1", "ch2", "pj1"]


def test_unconfirmed_chain_of_own_spends_is_trusted() -> None:
    data = e30_data()
    data["transactions"].append(
        {
            "id": "pay2",
            "type": "normal",
            "inputs": ["ch"],
            "outputs": [
                {"id": "x", "amount": 90_000, "own": False},
                {"id": "ch3", "amount": 399_000},
            ],
        }
    )
    assert "ch3" not in parse(data).wallet.waiting_confirmation()


def test_pockets_put_waiting_coins_apart() -> None:
    got = pockets(e30(), profile("standard"), FEERATE, height=TIP)
    apart = {a.coin: a for a in got.apart}
    assert {c for c, a in apart.items() if a.waiting} == {"R1", "ch2", "pj1"}
    assert {c for p in got.pockets for c in p.coins} == {"C1", "ch"}


def test_bench_note() -> None:
    assert eval_waiting_line(e30(), ["C1", "R1"], "es") == (
        "Sin confirmar: el Selector no usa R1 hasta que se confirme."
    )
    assert eval_waiting_line(e30(), ["C1", "ch"], "es") is None
