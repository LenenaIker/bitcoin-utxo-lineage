"""Compact block filters without a network: peers, starting points, the
passes of a recovery and the chain configuration (plan v1.0, step 5)."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import bdkpython as bdk
import pytest

from thegreycow import cbf
from thegreycow.cbf import (
    MAIN_CHECKPOINTS,
    SEGWIT_ACTIVATION,
    TAPROOT_ACTIVATION,
    ChainError,
    checkpoint_below,
    parse_peer,
    recovery_start,
)
from thegreycow.cli import EXIT_ERROR, EXIT_OK, main
from thegreycow.store import Store
from thegreycow.sync import (
    DEFAULT_STOP_GAP,
    ChainConfig,
    ChainSource,
    SourceKind,
    load_config,
    save_config,
)

Capture = pytest.CaptureFixture[str]
EXT, INT = bdk.KeychainKind.EXTERNAL, bdk.KeychainKind.INTERNAL


def public_descriptor() -> str:
    test = bdk.NetworkKind.TEST
    secret = bdk.DescriptorSecretKey(test, bdk.Mnemonic(bdk.WordCount.WORDS12), None)
    desc = bdk.Descriptor.new_bip84(secret, bdk.KeychainKind.EXTERNAL, test)
    return str(desc).split("#")[0].replace("/0/*", "/<0;1>/*")


@pytest.mark.parametrize(
    ("text", "network", "expected"),
    [
        ("127.0.0.1", "regtest", ("127.0.0.1", 18444)),
        ("192.168.1.10:8333", "bitcoin", ("192.168.1.10", 8333)),
        ("10.0.0.2", "bitcoin", ("10.0.0.2", 8333)),
        ("10.0.0.2", "testnet4", ("10.0.0.2", 48333)),
        ("10.0.0.2", "signet", ("10.0.0.2", 38333)),
        ("[::1]:18444", "regtest", ("::1", 18444)),
        ("[2001:db8::1]", "bitcoin", ("2001:db8::1", 8333)),
        ("::1", "bitcoin", ("::1", 8333)),
    ],
)
def test_peers(text: str, network: str, expected: tuple[str, int]) -> None:
    assert parse_peer(text, network) == expected


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("node.example.com:8333", "cbf_peer_ip"),
        ("abcdefghijklmnop.onion", "cbf_peer_ip"),
        ("[::1", "cbf_peer_ip"),
        ("127.0.0.1:0", "cbf_peer_port"),
        ("127.0.0.1:70000", "cbf_peer_port"),
        ("127.0.0.1:x", "cbf_peer_port"),
    ],
)
def test_bad_peers(text: str, key: str) -> None:
    with pytest.raises(ChainError) as info:
        parse_peer(text, "bitcoin")
    assert info.value.key == key
    assert "IP" in info.value.text("es") or key == "cbf_peer_port"


def test_ipv6_peer_becomes_a_bdk_address() -> None:
    assert cbf._ip("2001:db8::1") is not None
    assert cbf._ip("127.0.0.1") is not None


def test_checkpoints_are_sorted_and_known() -> None:
    heights = [h for h, _ in MAIN_CHECKPOINTS]
    assert heights == sorted(heights)
    assert all(
        len(block) == 64 and block.startswith("0000") for _, block in MAIN_CHECKPOINTS
    )
    assert checkpoint_below(SEGWIT_ACTIVATION) is None
    assert checkpoint_below(800_001) == MAIN_CHECKPOINTS[3]
    assert checkpoint_below(800_000) == MAIN_CHECKPOINTS[2]


def test_recovery_starts_before_the_activation_it_needs() -> None:
    wpkh, tr = (
        "wpkh([00000000/84h/0h/0h]xpub/<0;1>/*)",
        "tr([00000000/86h/0h/0h]xpub/<0;1>/*)",
    )
    assert recovery_start(wpkh, None)[0] == SEGWIT_ACTIVATION
    assert recovery_start(tr, None)[0] == TAPROOT_ACTIVATION
    assert recovery_start(wpkh, 600_000)[0] == SEGWIT_ACTIVATION
    assert recovery_start(wpkh, 720_000)[0] == TAPROOT_ACTIVATION
    assert recovery_start(tr, 650_000)[0] == TAPROOT_ACTIVATION
    assert recovery_start(tr, 905_123)[0] == 900_000
    assert recovery_start(wpkh, 2_000_000)[0] == 950_000


@pytest.mark.parametrize(
    ("before", "after", "again"),
    [
        ({EXT: -1, INT: -1}, {EXT: -1, INT: -1}, False),  # nothing at all
        ({EXT: -1, INT: -1}, {EXT: 29, INT: 3}, False),  # far from 400
        ({EXT: -1, INT: -1}, {EXT: 200, INT: 3}, True),  # 200 + 200 reaches 400
        ({EXT: -1, INT: -1}, {EXT: 199, INT: 3}, False),
        ({EXT: 200, INT: 3}, {EXT: 200, INT: 3}, False),  # nothing new
        ({EXT: 200, INT: 3}, {EXT: 450, INT: 3}, True),  # bound 600
        ({EXT: 200, INT: 3}, {EXT: 399, INT: 3}, False),
        ({EXT: 200, INT: 3}, {EXT: 200, INT: 203}, True),  # change keychain
    ],
)
def test_another_pass_when_a_used_script_nears_the_bound(
    before: dict[bdk.KeychainKind, int],
    after: dict[bdk.KeychainKind, int],
    again: bool,
) -> None:
    bound = cbf.lookahead(DEFAULT_STOP_GAP)
    assert cbf._needs_another_pass(before, after, bound, DEFAULT_STOP_GAP) is again


def test_filters_are_the_source_without_electrum(tmp_path: Path) -> None:
    public = public_descriptor()
    config = ChainConfig((public,), "regtest", peers=("127.0.0.1",))
    assert config.source is SourceKind.CBF
    assert ChainConfig((public,), "regtest", "tcp://x:1").source is SourceKind.ELECTRUM
    with Store.open_dir(tmp_path) as store:
        save_config(store, config)
        assert load_config(store) == config
        raw = store.get_json("chain")
        assert raw is not None
        assert raw["source"] == "cbf" and "electrum" not in raw
        dated = ChainConfig((public,), "regtest", peers=(), birthday=850_000)
        save_config(store, dated)
        assert load_config(store) == dated


def test_old_configurations_read_as_electrum(tmp_path: Path) -> None:
    """v0.2 to v0.6 saved no source."""
    public = public_descriptor()
    with Store.open_dir(tmp_path) as store:
        store.set_json(
            "chain",
            {
                "descriptors": [public],
                "network": "regtest",
                "electrum": "tcp://127.0.0.1:50001",
                "stop_gap": 200,
            },
        )
        config = load_config(store)
    assert config == ChainConfig((public,), "regtest", "tcp://127.0.0.1:50001", 200)
    assert config.source is SourceKind.ELECTRUM


@pytest.mark.parametrize(
    ("change", "key"),
    [
        ({"electrum": "tcp://x:1", "peers": ("127.0.0.1",)}, "cbf_with_electrum"),
        ({"electrum": "tcp://x:1", "birthday": 800_000}, "cbf_with_electrum"),
        ({"peers": ("node.example.com",)}, "cbf_peer_ip"),
        ({"birthday": -1}, "cbf_birthday"),
    ],
)
def test_bad_configurations(
    tmp_path: Path, change: dict[str, object], key: str
) -> None:
    config = ChainConfig((public_descriptor(),), "regtest", **change)  # type: ignore[arg-type]
    with Store.open_dir(tmp_path) as store, pytest.raises(ChainError) as info:
        save_config(store, config)
    assert info.value.key == key


def test_lookahead_follows_the_source(tmp_path: Path) -> None:
    """Filters need BDK to know twice the stop gap past the revealed
    scripts; Electrum keeps its stop gap."""
    public = public_descriptor()
    source = ChainSource(None, ChainConfig((public,), "regtest", stop_gap=7))
    wallet = source.wallets[0]
    far = wallet.peek_address(EXT, 13).address.script_pubkey()
    farther = wallet.peek_address(EXT, 14).address.script_pubkey()
    assert wallet.is_mine(far) and not wallet.is_mine(farther)
    electrum = ChainSource(None, ChainConfig((public,), "regtest", "tcp://x:1", 7))
    assert not electrum.wallets[0].is_mine(far)
    assert electrum.wallets[0].is_mine(
        wallet.peek_address(EXT, 6).address.script_pubkey()
    )


def test_cli_init_without_electrum_reads_filters(
    tmp_path: Path, capsys: Capture
) -> None:
    path = tmp_path / "d"
    public = public_descriptor()
    args = ["init", str(path), "--descriptor", public, "--network", "regtest"]
    assert main([*args, "--peer", "127.0.0.1", "--peer", "[::1]:18444"]) == EXIT_OK
    with Store.open_dir(path) as store:
        config = load_config(store)
    assert config is not None
    assert config.source is SourceKind.CBF
    assert config.peers == ("127.0.0.1", "[::1]:18444")


def test_cli_init_refuses_peers_with_electrum(tmp_path: Path, capsys: Capture) -> None:
    public = public_descriptor()
    code = main(
        [
            "init",
            str(tmp_path / "d"),
            "--descriptor",
            public,
            "--network",
            "regtest",
            "--electrum",
            "tcp://x:1",
            "--peer",
            "127.0.0.1",
        ]
    )
    assert code == EXIT_ERROR
    assert "no van con --electrum" in capsys.readouterr().err


def test_cli_init_refuses_a_named_peer(tmp_path: Path, capsys: Capture) -> None:
    public = public_descriptor()
    args = ["init", str(tmp_path / "d"), "--descriptor", public, "--network", "regtest"]
    assert main([*args, "--peer", "node.example.com"]) == EXIT_ERROR
    assert ".onion" in capsys.readouterr().err
    assert not (tmp_path / "d").exists()


class _LostClient:
    """A node that shakes hands and then stops, as when the peer leaves."""

    def __init__(self) -> None:
        self.infos = [bdk.Info.SUCCESSFUL_HANDSHAKE()]  # type: ignore[no-untyped-call]

    async def next_info(self) -> object:
        if self.infos:
            return self.infos.pop()
        await asyncio.sleep(3600)
        raise AssertionError

    async def next_warning(self) -> object:
        await asyncio.sleep(3600)
        raise AssertionError

    async def update(self) -> object:
        await asyncio.sleep(0.05)
        raise bdk.CbfError.NodeStopped()  # type: ignore[attr-defined]


def test_a_node_that_stops_after_the_handshake_lost_its_peers() -> None:
    with pytest.raises(ChainError) as caught:
        asyncio.run(cbf._update(_LostClient(), lambda h, p: None))  # type: ignore[arg-type]
    assert caught.value.key == "cbf_lost_peers"


class _FewPeersClient(_LostClient):
    """What testnet4 did through Tor with the seeds on 2026-11-20: a
    handshake, the node asking for more peers than it can keep, and a
    stop."""

    def __init__(self) -> None:
        super().__init__()
        self.warnings = [bdk.Warning.NEED_CONNECTIONS()]  # type: ignore[no-untyped-call]

    async def next_warning(self) -> object:
        if self.warnings:
            return self.warnings.pop()
        await asyncio.sleep(3600)
        raise AssertionError


def test_a_node_that_never_has_enough_peers_says_so() -> None:
    with pytest.raises(ChainError) as caught:
        asyncio.run(cbf._update(_FewPeersClient(), lambda h, p: None))  # type: ignore[arg-type]
    assert caught.value.key == "cbf_few_peers"
    assert "tgc net --peer" in caught.value.text("es")


MISFIT = (
    "Unexpected header syncing error: the peer sent us a chain that does not "
    "connect to any header of ours."
)
"""What bdk_kyoto said on testnet4 after a reorg of 13 blocks (2026-11-18)."""


class _MisfitClient(_LostClient):
    """A node that shakes hands, finds that the peer's headers do not fit
    its chain, bans the peer and stops."""

    def __init__(self) -> None:
        super().__init__()
        self.warnings = [bdk.Warning.UNEXPECTED_SYNC_ERROR(warning=MISFIT)]

    async def next_warning(self) -> object:
        if self.warnings:
            return self.warnings.pop()
        await asyncio.sleep(3600)
        raise AssertionError


def test_a_node_that_bans_its_peer_says_the_data_did_not_fit() -> None:
    with pytest.raises(ChainError) as caught:
        asyncio.run(cbf._update(_MisfitClient(), lambda h, p: None))  # type: ignore[arg-type]
    assert caught.value.key == "cbf_sync_error"
    assert MISFIT in caught.value.text("es")


class _SyncedWallet:
    """A wallet that has synced before, with a checkpoint at every block
    from 1000 down to 800."""

    def latest_checkpoint(self) -> object:
        return SimpleNamespace(height=1000)

    def checkpoints(self) -> list[object]:
        block = MAIN_CHECKPOINTS[-1][1]
        return [SimpleNamespace(height=h, hash=block) for h in range(1000, 799, -1)]


def _failing_once(seen: list[object], failure: str) -> object:
    def run(wallet: object, config: object, scan_type: object, report: object) -> None:
        seen.append(scan_type)
        if len(seen) == 1:
            fields = {"detail": MISFIT} if failure == "cbf_sync_error" else {}
            raise ChainError(failure, seconds=30, **fields)

    return run


def test_a_mainnet_sync_that_does_not_connect_runs_again_a_day_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After a reorg deeper than where bdk_kyoto starts a sync, the sync
    runs again as a recovery with the same scripts, from the wallet's
    checkpoint a day below its tip."""
    seen: list[object] = []
    monkeypatch.setattr(cbf, "_run", _failing_once(seen, "cbf_sync_error"))
    config = cbf.CbfConfig("bitcoin", ("127.0.0.1",), DEFAULT_STOP_GAP, None, None)
    wallet: Any = _SyncedWallet()
    cbf._scan_wallet(wallet, "wpkh(x)", config, lambda h, p: None)
    first, second = seen
    assert isinstance(first, bdk.ScanType.SYNC)
    assert isinstance(second, bdk.ScanType.RECOVERY)
    assert second.used_script_index == cbf.lookahead(DEFAULT_STOP_GAP)
    assert isinstance(second.checkpoint, bdk.RecoveryPoint.OTHER)
    assert second.checkpoint.birthday.height == 1000 - cbf.REORG_RETRY_DEPTH


def test_off_mainnet_a_sync_that_does_not_connect_asks_for_a_new_wallet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Off mainnet bdk-ffi only starts at genesis, and inserting every block
    below a long chain never ends: the wallet is made again instead."""
    seen: list[object] = []
    monkeypatch.setattr(cbf, "_run", _failing_once(seen, "cbf_sync_error"))
    config = cbf.CbfConfig("testnet4", ("127.0.0.1",), DEFAULT_STOP_GAP, None, None)
    wallet: Any = _SyncedWallet()
    with pytest.raises(cbf.NeedsRebuild) as caught:
        cbf._scan_wallet(wallet, "wpkh(x)", config, lambda h, p: None)
    assert caught.value.detail == MISFIT
    assert len(seen) == 1


def test_other_failures_of_a_sync_are_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[object] = []
    monkeypatch.setattr(cbf, "_run", _failing_once(seen, "cbf_lost_peers"))
    config = cbf.CbfConfig("bitcoin", ("127.0.0.1",), DEFAULT_STOP_GAP, None, None)
    wallet: Any = _SyncedWallet()
    with pytest.raises(ChainError):
        cbf._scan_wallet(wallet, "wpkh(x)", config, lambda h, p: None)
    assert len(seen) == 1


def _cbf_dir(path: Path, encrypted: bool) -> None:
    """A data directory that reads the chain by filters; without
    encryption, as v0.2 to v0.6 left it (a plain store, BDK in a file)."""
    if encrypted:
        args = ["init", str(path), "--descriptor", public_descriptor()]
        assert main([*args, "--network", "regtest", "--peer", "127.0.0.1"]) == EXIT_OK
        return
    path.mkdir()
    db = sqlite3.connect(path / "tgc.sqlite")
    db.execute("CREATE TABLE start (x)")
    db.execute("DROP TABLE start")
    db.close()
    config = ChainConfig((public_descriptor(),), "regtest", peers=("127.0.0.1",))
    with Store.open_dir(path) as store:
        assert not store.encrypted
        save_config(store, config)
        ChainSource(store, config).persist()


@pytest.mark.parametrize("encrypted", [True, False])
def test_a_wallet_that_needs_a_rebuild_is_made_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, encrypted: bool
) -> None:
    """The scan asks for wallet 0 to be made again: its BDK state is
    forgotten and the scan runs once more on a new, empty wallet."""
    path = tmp_path / "d"
    _cbf_dir(path, encrypted)
    forgotten: list[str] = []
    monkeypatch.setattr(
        Store, "delete_bdk_changesets", lambda self, d: forgotten.append(d)
    )
    original_unlink = Path.unlink

    def unlink(self: Path, missing_ok: bool = False) -> None:
        forgotten.append(self.name)
        original_unlink(self, missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    with Store.open_dir(path) as store:
        config = load_config(store)
        assert config is not None
        source = ChainSource(store, config)
        old = source.wallets[0]
        calls: list[bdk.Wallet] = []

        def scan(wallets: list[bdk.Wallet], *rest: object) -> None:
            calls.append(wallets[0])
            if len(calls) == 1:
                raise cbf.NeedsRebuild(MISFIT, 0)

        monkeypatch.setattr(cbf, "scan", scan)
        assert source.scan() == 0
    assert len(calls) == 2 and calls[0] is old and calls[1] is not old
    assert forgotten == ([config.descriptors[0]] if encrypted else ["bdk-0.sqlite"])
    if not encrypted:
        assert (path / "bdk-0.sqlite").exists()


def test_a_wallet_is_made_again_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    config = ChainConfig((public_descriptor(),), "regtest", peers=("127.0.0.1",))
    source = ChainSource(None, config)
    calls: list[bdk.Wallet] = []

    def scan(wallets: list[bdk.Wallet], *rest: object) -> None:
        calls.append(wallets[0])
        raise cbf.NeedsRebuild(MISFIT, 0)

    monkeypatch.setattr(cbf, "scan", scan)
    with pytest.raises(ChainError) as caught:
        source.scan()
    assert caught.value.key == "cbf_sync_error"
    assert MISFIT in caught.value.text("en")
    assert len(calls) == 2
