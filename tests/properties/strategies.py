"""Hypothesis strategies: small random wallets that pass validation.

The generator builds the wallet step by step, only spending coins that are
still unspent, so every example is a valid wallet file.
"""

from __future__ import annotations

from typing import Any

from hypothesis import strategies as st

from thegreycow.core.model.domain import ORIGIN_CLASSES, FounderClass
from thegreycow.wallet_file import WalletFile, parse

DEN = 100_000
PROVIDERS = [None, "Kraken", "Bitstamp"]
ADDRESSES = [None, None, None, "addrA", "addrB"]


@st.composite
def wallets(draw: st.DrawFn, max_steps: int = 10) -> WalletFile:
    founders = []
    for i in range(draw(st.integers(1, 4))):
        cls = draw(st.sampled_from(ORIGIN_CLASSES))
        entry: dict[str, Any] = {"id": f"F{i}", "class": cls.value}
        if cls in (FounderClass.KYC, FounderClass.ID):
            entry["provider"] = draw(st.sampled_from(PROVIDERS))
        founders.append(entry)

    txs: list[dict[str, Any]] = []
    unspent: dict[str, int] = {}  # coin -> amount
    rounds: dict[str, int] = {}  # coinjoin id -> own outputs at DEN
    counter = 0

    def new_id(prefix: str) -> str:
        nonlocal counter
        counter += 1
        return f"{prefix}{counter}"

    def deposit() -> None:
        outputs = []
        for _ in range(draw(st.integers(1, 2))):
            out: dict[str, Any] = {"id": new_id("d"), "amount": 200_000}
            if draw(st.integers(0, 9)) > 0:  # 10 % unlabelled
                out["founder"] = draw(st.sampled_from(founders))["id"]
            if (addr := draw(st.sampled_from(ADDRESSES))) is not None:
                out["address"] = addr
            outputs.append(out)
            unspent[out["id"]] = out["amount"]
        txs.append(
            {
                "id": new_id("rx"),
                "type": "receive",
                "height": 10 * len(txs),
                "outputs": outputs,
            }
        )

    def coinjoin() -> None:
        coins = draw(
            st.lists(
                st.sampled_from(sorted(unspent)), min_size=1, max_size=2, unique=True
            )
        )
        k = draw(st.integers(2, 20))
        j = draw(st.integers(1, min(3, k)))
        foreign = draw(st.integers(1, k))
        tid = new_id("cj")
        outputs: list[dict[str, Any]] = [
            {"id": new_id("m"), "amount": DEN} for _ in range(j)
        ]
        if draw(st.booleans()):
            outputs.append({"id": new_id("c"), "amount": 50_000})
        tx: dict[str, Any] = {
            "id": tid,
            "type": "coinjoin",
            "height": 10 * len(txs),
            "k": {DEN: k},
            "foreign_inputs": foreign,
            "inputs": coins,
            "outputs": outputs,
        }
        if draw(st.booleans()):
            tx["k_pair"] = {DEN: draw(st.integers(1, k))}
        remix_peers: bool = draw(st.booleans())
        if rounds and remix_peers:
            prev = draw(st.sampled_from(sorted(rounds)))
            prev_tx = next(t for t in txs if t["id"] == prev)
            room = min(prev_tx["k"][DEN] - rounds[prev], foreign)
            if room > 0:
                tx["foreign_from"] = {prev: {DEN: draw(st.integers(1, room))}}
        for c in coins:
            del unspent[c]
        for o in outputs:
            unspent[o["id"]] = o["amount"]
        rounds[tid] = j
        txs.append(tx)

    def normal() -> None:
        coins = draw(
            st.lists(
                st.sampled_from(sorted(unspent)), min_size=1, max_size=3, unique=True
            )
        )
        total = sum(unspent[c] for c in coins)
        outputs: list[dict[str, Any]] = []
        pay = 0
        if draw(st.booleans()):
            pay = total // 3
            outputs.append(
                {
                    "id": new_id("p"),
                    "amount": pay,
                    "own": False,
                    "address": f"shop{counter}",
                }
            )
        change_id = new_id("ch")
        change_amount = total - pay - 1_000
        change: dict[str, Any] = {"id": change_id, "amount": change_amount}
        if (addr := draw(st.sampled_from(ADDRESSES))) is not None:
            change["address"] = addr
        outputs.append(change)
        for c in coins:
            del unspent[c]
        unspent[change_id] = change_amount
        txs.append(
            {
                "id": new_id("tx"),
                "type": "normal",
                "height": 10 * len(txs),
                "inputs": coins,
                "outputs": outputs,
            }
        )

    deposit()
    for _ in range(draw(st.integers(0, max_steps))):
        action = draw(st.sampled_from(["deposit", "coinjoin", "coinjoin", "normal"]))
        if action == "deposit" or not unspent:
            deposit()
        elif action == "coinjoin":
            coinjoin()
        else:
            normal()

    profiles = {
        "custom": {"base": "standard", "r1_permissive": True, "sybil_discount": 0.0}
    }
    return parse({"founders": founders, "transactions": txs, "profiles": profiles})
