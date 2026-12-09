"""Compact block filters on regtest (plan v1.0, step 5).

The wallet is a fresh BIP-84 key made here; TheGreyCow only sees its public
descriptor. The node of the stack serves filters (``-blockfilterindex
-peerblockfilters``) on 127.0.0.1:18444."""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path
from typing import Any

import pytest
from chains import CBF_PEER, address, public_descriptor
from harness import ELECTRUM_URL, BitcoinCore, wait_until

from thegreycow import cbf
from thegreycow.cbf import ChainError
from thegreycow.cli import EXIT_OK, main
from thegreycow.store import Store
from thegreycow.sync import ChainConfig, save_config, sync

PEER = CBF_PEER
Capture = pytest.CaptureFixture[str]


def synced(path: Path, config: ChainConfig) -> tuple[int, set[str]]:
    with Store.open_dir(path) as store:
        save_config(store, config)
        report = sync(store)
    return report.tip_height, {t.id for t in report.converted.wallet.transactions}


def test_filters_see_what_electrum_sees(core: BitcoinCore, tmp_path: Path) -> None:
    desc = public_descriptor()
    txids = {core.send(address(desc, i), 200_000 + i) for i in (0, 3, 7)}
    core.mine(1)
    tip, found = synced(
        tmp_path / "cbf", ChainConfig((desc,), "regtest", peers=(PEER,))
    )
    assert found == txids
    assert tip == core.height()

    def electrum_sees_them() -> bool:
        _, seen = synced(tmp_path / "el", ChainConfig((desc,), "regtest", ELECTRUM_URL))
        return seen == txids

    wait_until(electrum_sees_them, 90, "electrs to index the deposits")


def test_later_syncs_start_from_the_wallet(core: BitcoinCore, tmp_path: Path) -> None:
    desc = public_descriptor()
    config = ChainConfig((desc,), "regtest", peers=(PEER,))
    first = core.send(address(desc, 0), 300_000)
    core.mine(1)
    assert synced(tmp_path / "d", config)[1] == {first}
    second = core.send(address(desc, 1), 400_000)
    core.mine(2)
    tip, found = synced(tmp_path / "d", config)
    assert found == {first, second}
    assert tip == core.height()


def test_a_sync_survives_a_reorg_deeper_than_where_it_starts(
    core: BitcoinCore, tmp_path: Path
) -> None:
    """bdk_kyoto starts a sync eight blocks below the wallet's tip. After a
    reorg of 13 blocks, as testnet4 had on 2026-11-18, the peer's headers do
    not connect; off mainnet the wallet is made again from genesis. It sees
    the new chain, keeps the deposit below the reorg and keeps the one in
    the blocks the reorg took away only if the new chain confirms it again
    (Core puts it back in its mempool unless it spends a coinbase of those
    blocks)."""
    desc = public_descriptor()
    config = ChainConfig((desc,), "regtest", peers=(PEER,))
    kept = core.send(address(desc, 0), 300_000)
    core.mine(20)
    depth = 13
    fork = core.height() - depth + 1
    core.mine(depth - 1)
    gone_block = core.node.call("getblockhash", core.height() - depth + 2)
    gone = core.send(address(desc, 1), 200_000)
    core.mine(1)
    assert synced(tmp_path / "d", config)[1] == {kept, gone}
    fork_hash = core.node.call("getblockhash", fork)
    core.node.call("invalidateblock", fork_hash)
    assert core.node.call("getblockheader", gone_block)["confirmations"] == -1
    core.mine(depth + 1)
    # The old branch is shorter now: back to valid, so no block of the stack
    # stays invalid (the Wasabi daemons loop on one; seen 2026-11-18).
    core.node.call("reconsiderblock", fork_hash)
    later = core.send(address(desc, 2), 400_000)
    core.mine(1)
    again = core.raw_tx(gone).get("confirmations", 0) > 0
    tip, found = synced(tmp_path / "d", config)
    assert found == {kept, later} | ({gone} if again else set())
    assert tip == core.height()


def test_recovery_runs_again_near_the_bound(
    core: BitcoinCore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stop gap 10, so a pass looks at the 20 scripts past the last used
    one. Each deposit is in its own block, within the stop gap of the one
    before, so the scripts are found one pass at a time, as an Electrum scan
    with the same stop gap finds them. The fourth pass finds nothing new and
    ends the recovery; the deposit at 60 is out of every pass."""
    desc = public_descriptor()
    txids = set()
    for i in (5, 15, 25, 35):
        txids.add(core.send(address(desc, i), 100_000 + i))
        core.mine(1)
    far = core.send(address(desc, 60), 99_000)
    core.mine(1)
    runs: list[object] = []
    real = cbf._run

    def counted(*args: Any) -> None:
        runs.append(args[2])
        real(*args)

    monkeypatch.setattr(cbf, "_run", counted)
    config = ChainConfig((desc,), "regtest", stop_gap=10, peers=(PEER,))
    _, found = synced(tmp_path / "d", config)
    assert found == txids
    assert far not in found
    assert len(runs) == 4


def test_unconfirmed_coins_are_not_seen(core: BitcoinCore, tmp_path: Path) -> None:
    desc = public_descriptor()
    confirmed = core.send(address(desc, 0), 500_000)
    core.mine(1)
    core.send(address(desc, 1), 600_000)  # stays in the mempool
    config = ChainConfig((desc,), "regtest", peers=(PEER,))
    assert synced(tmp_path / "d", config)[1] == {confirmed}
    core.mine(1)


def test_cli_init_and_sync_with_filters(
    core: BitcoinCore, tmp_path: Path, capsys: Capture
) -> None:
    desc = public_descriptor()
    txid = core.send(address(desc, 2), 700_000)
    core.mine(1)
    data = str(tmp_path / "d")
    init = ["init", data, "--descriptor", desc, "--network", "regtest"]
    assert main([*init, "--peer", PEER]) == EXIT_OK
    capsys.readouterr()
    assert main(["sync", data]) == EXIT_OK
    assert "lo que no se ha confirmado todavía no se ve" in capsys.readouterr().out
    assert main(["sync", data, "--json"]) == EXIT_OK
    result = json.loads(capsys.readouterr().out)
    assert result["source"] == "cbf"
    assert result["transactions"] == 1
    assert result["unlabelled"] == [f"{txid}:{_vout(core, txid, 700_000)}"]


def _vout(core: BitcoinCore, txid: str, sats: int) -> int:
    for out in core.raw_tx(txid)["vout"]:
        if round(out["value"] * 100_000_000) == sats:
            return int(out["n"])
    raise AssertionError(txid)


def test_no_peer_fails_with_a_message(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cbf, "CONNECT_TIMEOUT", 2.0)
    with socket.socket() as s:  # a port nobody listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    desc = public_descriptor()
    config = ChainConfig((desc,), "regtest", peers=(f"127.0.0.1:{port}",))
    start = time.monotonic()
    with pytest.raises(ChainError) as info:
        synced(tmp_path / "d", config)
    assert info.value.key == "cbf_no_peer"
    assert time.monotonic() - start < 15
