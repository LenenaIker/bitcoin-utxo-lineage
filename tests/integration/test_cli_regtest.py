"""Step 9: the whole flow through tgc, on regtest."""

from __future__ import annotations

import json
from pathlib import Path

import bdkpython as bdk
import pytest
from chains import Chain
from harness import ELECTRUM_URL, BitcoinCore, WasabiWallet, wait_until

from thegreycow.cli import EXIT_OK, main

Capture = pytest.CaptureFixture[str]


def tgc(capsys: Capture, *args: str) -> dict[str, object]:
    code = main([*args, "--json"])
    out = capsys.readouterr().out
    assert code == EXIT_OK, out
    result: dict[str, object] = json.loads(out)
    return result


def test_init_sync_label_send(
    core: BitcoinCore, tmp_path: Path, capsys: Capture, chain: Chain
) -> None:
    wasabi = WasabiWallet.create("alice", chain.name("cli"))
    deposits = [core.send(wasabi.new_address(), a) for a in (300_000, 500_000)]
    core.mine(1)
    wait_until(lambda: len(wasabi.unspent()) == 2, 120, "deposits")

    data = tmp_path / "wallet"
    args = ["init", str(data), "--network", "regtest", *chain.init_args()]
    for desc in wasabi.descriptors():
        args += ["--descriptor", desc]
    tgc(capsys, *args)

    def synced() -> bool:
        return tgc(capsys, "sync", str(data))["unspent"] == 2

    wait_until(synced, 90, "tgc sync")
    report = tgc(capsys, "sync", str(data))
    assert len(report["unlabelled"]) == 2  # type: ignore[arg-type]
    for txid in deposits:
        tgc(capsys, "label", str(data), txid, "KYC:Kraken")
    assert tgc(capsys, "sync", str(data))["unlabelled"] == []

    destination = core.miner.call("getnewaddress")
    out = tmp_path / "pay.psbt"
    result = tgc(
        capsys,
        "send",
        str(data),
        "--to",
        destination,
        "--amount",
        "650000",
        "--feerate",
        "2",
        "--psbt",
        str(out),
    )
    proposals = result["proposals"]
    assert isinstance(proposals, list) and len(proposals[0]["coins"]) == 2
    psbt = bdk.Psbt(out.read_text("ascii").strip())
    for signer in wasabi.signers():
        signer.sign(psbt)
    assert wasabi.signers()[0].finalize_psbt(psbt)
    txid = core.node.call("sendrawtransaction", psbt.extract_tx().serialize().hex())
    assert txid == result["txid"]


def test_send_max_spends_everything_to_one_output(
    core: BitcoinCore, tmp_path: Path, capsys: Capture, chain: Chain
) -> None:
    """Step 6 of v0.3: the most without a serious warning, no change."""
    wasabi = WasabiWallet.create("alice", chain.name("cli-max"))
    deposits = [core.send(wasabi.new_address(), a) for a in (300_000, 500_000)]
    core.mine(1)
    wait_until(lambda: len(wasabi.unspent()) == 2, 120, "deposits")
    data = tmp_path / "wallet"
    args = ["init", str(data), "--network", "regtest", *chain.init_args()]
    for desc in wasabi.descriptors():
        args += ["--descriptor", desc]
    tgc(capsys, *args)
    wait_until(lambda: tgc(capsys, "sync", str(data))["unspent"] == 2, 90, "sync")
    for txid in deposits:
        tgc(capsys, "label", str(data), txid, "KYC:Kraken")

    destination = core.miner.call("getnewaddress")
    out = tmp_path / "max.psbt"
    result = tgc(
        capsys,
        "send",
        str(data),
        "--to",
        destination,
        "--max",
        "--feerate",
        "2",
        "--psbt",
        str(out),
    )
    chosen = result["no_serious"]
    assert isinstance(chosen, dict) and len(chosen["coins"]) == 2
    assert chosen["amount"] == 800_000 - chosen["fee"]
    psbt = bdk.Psbt(out.read_text("ascii").strip())
    tx = psbt.extract_tx_unchecked_fee_rate()
    assert [o.value.to_sat() for o in tx.output()] == [chosen["amount"]]
    for signer in wasabi.signers():
        signer.sign(psbt)
    assert wasabi.signers()[0].finalize_psbt(psbt)
    txid = core.node.call("sendrawtransaction", psbt.extract_tx().serialize().hex())
    assert txid == result["txid"]


def test_exclusion_calls_work_in_wasabi(
    core: BitcoinCore, tmp_path: Path, capsys: Capture
) -> None:
    """Step 8 of v0.3: the printed RPC calls exclude the coins in Wasabi."""
    wasabi = WasabiWallet.create("alice", "cli-excl")
    labelled = core.send(wasabi.new_address(), 300_000)
    unlabelled = core.send(wasabi.new_address(), 200_000)
    core.mine(1)
    wait_until(lambda: len(wasabi.unspent()) == 2, 120, "deposits")
    data = tmp_path / "wallet"
    args = ["init", str(data), "--network", "regtest", "--electrum", ELECTRUM_URL]
    for desc in wasabi.descriptors():
        args += ["--descriptor", desc]
    tgc(capsys, *args)
    wait_until(lambda: tgc(capsys, "sync", str(data))["unspent"] == 2, 90, "sync")
    tgc(capsys, "label", str(data), labelled, "KYC:Kraken")

    advice = tgc(capsys, "exclusions", str(data))
    excluded = advice["excluded"]
    assert isinstance(excluded, list) and len(excluded) == 1
    assert excluded[0]["txid"] == unlabelled and excluded[0]["rule"] == "R0"
    rpc = advice["rpc"]
    assert isinstance(rpc, list)
    for payload in rpc:
        wasabi.rpc.call(payload["method"], *payload["params"])

    def flags() -> dict[str, bool]:
        return {c["txid"]: c["excludedFromCoinjoin"] for c in wasabi.unspent()}

    wait_until(lambda: flags()[unlabelled], 30, "coin excluded")
    assert flags() == {unlabelled: True, labelled: False}
