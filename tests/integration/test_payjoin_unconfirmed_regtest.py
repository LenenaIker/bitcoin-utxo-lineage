"""E29 and E30 on regtest (plan v1.0, step 2): a real payjoin signed by two
Bitcoin Core wallets, and coins still in the mempool.

Core wallets are enough here: neither case needs a coinjoin, and Core signs
only its own inputs of a PSBT, as the two parties of a payjoin do."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

import pytest
from harness import (
    BITCOIN_RPC,
    ELECTRUM_URL,
    SATS_PER_BTC,
    BitcoinCore,
    JsonRpc,
    wait_until,
)

from thegreycow.cli import EXIT_BLOCKED, EXIT_OK, main

Capture = pytest.CaptureFixture[str]


def tgc(capsys: Capture, *args: str, code: int = EXIT_OK) -> dict[str, Any]:
    got = main([*args, "--json"])
    out = capsys.readouterr().out
    assert got == code, out
    result: dict[str, Any] = json.loads(out)
    return result


class CoreWallet:
    """A descriptor wallet of the node, seen by TheGreyCow through its
    public descriptor."""

    def __init__(self, core: BitcoinCore, prefix: str) -> None:
        self.name = f"{prefix}-{uuid.uuid4().hex[:8]}"
        core.node.call("createwallet", self.name)
        self.rpc = JsonRpc(f"{BITCOIN_RPC}/wallet/{self.name}")

    def address(self) -> str:
        return str(self.rpc.call("getnewaddress", "", "bech32"))

    def descriptor(self) -> str:
        """The wpkh receive descriptor as a two-path one (receive and change)."""
        found = [
            d["desc"]
            for d in self.rpc.call("listdescriptors")["descriptors"]
            if d["desc"].startswith("wpkh(") and d["active"] and not d["internal"]
        ]
        body = found[0].split("#")[0]
        return re.sub(r"/0/\*\)$", "/<0;1>/*)", body)

    def coin(self, txid: str) -> dict[str, Any]:
        coins = [u for u in self.rpc.call("listunspent", 0) if u["txid"] == txid]
        assert len(coins) == 1
        return dict(coins[0])


def init(capsys: Capture, wallet: CoreWallet, path: Path) -> None:
    tgc(
        capsys,
        "init",
        str(path),
        "--network",
        "regtest",
        "--electrum",
        ELECTRUM_URL,
        "--descriptor",
        wallet.descriptor(),
    )


def synced(capsys: Capture, path: Path, transactions: int) -> dict[str, Any]:
    last: dict[str, Any] = {}

    def check() -> bool:
        last.update(tgc(capsys, "sync", str(path)))
        return int(last["transactions"]) == transactions

    wait_until(check, 90, f"tgc to see {transactions} transactions")
    return last


def sats(btc: float) -> int:
    return round(btc * SATS_PER_BTC)


def test_payjoin_seen_by_both_parties(
    core: BitcoinCore, tmp_path: Path, capsys: Capture
) -> None:
    payer = CoreWallet(core, "payer")
    payee = CoreWallet(core, "payee")
    paid = core.send(payer.address(), 1_000_000)
    own = core.send(payee.address(), 400_000)
    core.mine(1)
    a, b = payer.coin(paid), payee.coin(own)

    # The payee adds its coin and takes the payment plus that coin in one
    # output (BIP78); the payer keeps its change.
    payment, fee = 300_000, 1_000
    outputs = [
        {payee.address(): (sats(b["amount"]) + payment) / SATS_PER_BTC},
        {payer.address(): (sats(a["amount"]) - payment - fee) / SATS_PER_BTC},
    ]
    inputs = [{"txid": c["txid"], "vout": c["vout"]} for c in (a, b)]
    psbt = core.node.call("createpsbt", inputs, outputs)
    psbt = payer.rpc.call("walletprocesspsbt", psbt)["psbt"]
    psbt = payee.rpc.call("walletprocesspsbt", psbt)["psbt"]
    final = core.node.call("finalizepsbt", psbt)
    assert final["complete"]
    pj = core.node.call("sendrawtransaction", final["hex"])
    core.mine(1)

    receiving = tmp_path / "payee"
    init(capsys, payee, receiving)
    report = synced(capsys, receiving, 2)
    assert {"kind": "payjoin_received", "txid": pj, "amount": payment} in report[
        "warnings"
    ]
    own_coin = f"{own}:{b['vout']}"
    assert set(report["unlabelled"]) == {own_coin, f"{pj}:payjoin"}
    tgc(capsys, "label", str(receiving), own_coin, "KYC:Kraken")
    labelled = tgc(capsys, "label", str(receiving), pj, "F2F-anon")
    assert "juntó tus monedas del grupo" in labelled["note"]
    report = tgc(capsys, "sync", str(receiving))
    assert report["warnings"] == [] and report["unlabelled"] == []

    paying = tmp_path / "payer"
    init(capsys, payer, paying)
    report = synced(capsys, paying, 2)
    assert {"kind": "payjoin_sent", "txid": pj} in report["warnings"]
    assert report["unlabelled"] == [f"{paid}:{a['vout']}"]


def test_mempool_coins_wait_and_own_change_is_used(
    core: BitcoinCore, tmp_path: Path, capsys: Capture
) -> None:
    wallet = CoreWallet(core, "mempool")
    deposit = core.send(wallet.address(), 600_000)
    core.mine(1)
    pay = str(wallet.rpc.call("sendtoaddress", core.miner.call("getnewaddress"), 0.001))
    received = core.send(wallet.address(), 500_000)
    change = next(
        f"{pay}:{o['n']}"
        for o in core.raw_tx(pay)["vout"]
        if sats(o["value"]) != 100_000
    )
    r1 = f"{received}:{wallet.coin(received)['vout']}"

    path = tmp_path / "wallet"
    init(capsys, wallet, path)
    synced(capsys, path, 3)
    for txid in (deposit, received):
        tgc(capsys, "label", str(path), txid, "KYC:Kraken")

    send = [
        "send",
        str(path),
        "--to",
        core.miner.call("getnewaddress"),
        "--feerate",
        "1",
    ]
    small = tgc(capsys, *send, "--amount", "200000")
    assert small["waiting"] == [r1]
    assert small["proposals"][0]["coins"] == [change]
    assert small["proposals"][0]["unconfirmed"] == [change]

    large = tgc(capsys, *send, "--amount", "800000", code=EXIT_BLOCKED)
    assert large["proposals"] == []
    assert large["waiting_could_pay"] == 500_000

    core.mine(1)

    def confirmed() -> bool:
        tgc(capsys, "sync", str(path))
        main([*send, "--amount", "800000", "--json"])
        got = json.loads(capsys.readouterr().out)
        return got["waiting"] == [] and bool(got["proposals"])

    wait_until(confirmed, 90, "tgc to see the confirmations")
    after = tgc(capsys, *send, "--amount", "800000")
    assert sorted(after["proposals"][0]["coins"]) == sorted([change, r1])
    assert after["proposals"][0]["unconfirmed"] == []
