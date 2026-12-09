"""Chain sync by compact block filters (BIP-157/158) with Kyoto.

The light client asks full nodes for
the filters of every block, matches them against the wallet's scripts and
downloads only the blocks that match: no server learns the addresses.

What bdkpython 3.1.1 (bdk_kyoto 0.17.1, bip157 0.6.3) gives, and how it is
used here:

- One node per wallet (``CbfBuilder.build`` takes one). The descriptors of a
  data directory are synced one after the other.
- No mempool: only confirmed transactions are seen.
- A first sync is a *recovery* from a checkpoint. Kyoto only looks for the
  scripts up to ``used_script_index`` past the last revealed one on each
  keychain, and BDK only keeps what pays to the revealed scripts plus its
  lookahead. Both are twice the stop gap (``lookahead``), and the recovery
  runs again from a later block when a used script comes within the stop
  gap of that bound (``_needs_another_pass``). Later syncs start from the
  wallet's own checkpoint and look for the revealed scripts plus the
  lookahead.
- A later sync starts eight checkpoints below the wallet's tip
  (``IMPOSSIBLE_REORG_DEPTH`` in bdk_kyoto). After a deeper reorg the
  headers the peer sends do not connect, the node warns
  ``UNEXPECTED_SYNC_ERROR`` and stops. Testnet4 has had reorgs of 13
  blocks. On mainnet that sync runs once more as a recovery from about a
  day back (``_deep_start``), with the same scripts. Elsewhere bdk-ffi only
  starts at genesis, and bdk_kyoto puts every block into the wallet's chain
  with ``CheckPoint::insert``, which rebuilds the part above it: below a
  chain of one checkpoint per block that is quadratic and never ends (it
  also runs on the Python thread, so nothing else moves). There the scan
  raises ``NeedsRebuild`` and the caller makes the wallet again, empty, for
  a first sync.
- On mainnet a recovery starts one block before the activation of Taproot
  (``tr()`` descriptors) or SegWit (the others), or at the latest known
  block below the user's ``birthday``. On every other network bdk-ffi starts
  from the genesis block, whatever is asked.
- Peers and the SOCKS5 proxy are IP addresses only; ``thegreycow.net``
  decides the proxy and, behind Tor, finds the peers.
- ``data_dir`` is accepted but bip157 0.6.3 does not write anything there
  yet; it points inside the data directory so a later version does not
  write into the working directory.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import bdkpython as bdk

from thegreycow.errors import LocalizedError
from thegreycow.files import make_private_dir

DEFAULT_PORTS: Mapping[str, int] = {
    "bitcoin": 8333,
    "testnet": 18333,
    "testnet4": 48333,
    "signet": 38333,
    "regtest": 18444,
}

SEGWIT_ACTIVATION = 481_823
TAPROOT_ACTIVATION = 709_631

MAIN_CHECKPOINTS: tuple[tuple[int, str], ...] = (
    # bip157's own: one block before each activation.
    (
        SEGWIT_ACTIVATION,
        "000000000000000000cbeff0b533f8e1189cf09dfbebf57a8ebe349362811b80",
    ),
    (
        TAPROOT_ACTIVATION,
        "000000000000000000013712fc242ee6dd28476d0e9c931c75f83e6974c6bccc",
    ),
    # Checked on mempool.space and blockstream.info on 2026-11-16.
    (750_000, "0000000000000000000592a974b1b9f087cb77628bb4a097d5c2c11b3476a58e"),
    (800_000, "00000000000000000002a7c4c1e48d76c5a37902165a270156b7a8d72728a054"),
    (850_000, "00000000000000000002a0b5db2a7f8d9087464c2586b546be7bce8eb53b8187"),
    (900_000, "000000000000000000010538edbfd2d5b809a33dd83f284aeea41c6d0d96968a"),
    (950_000, "000000000000000000010b93c9ea1c29fea277383f0f7d1f26de8b5802e885ff"),
)
"""Known mainnet blocks a recovery can start after, by height."""

CONNECT_TIMEOUT = 30.0
"""Seconds to wait for the first handshake with a peer."""
STALL_TIMEOUT = 180.0
"""Seconds without any news from the node before giving up."""
REORG_RETRY_DEPTH = 144
"""Blocks below the wallet's tip where a sync that did not connect starts
again on mainnet (about a day, far past any reorg seen there)."""


class NeedsRebuild(Exception):
    """Off mainnet, the wallet at ``index`` no longer connects to the
    peer's chain; ``detail`` is what bip157 said. Its state has to be made
    again from nothing (see the module's notes)."""

    def __init__(self, detail: str, index: int = 0) -> None:
        super().__init__(detail)
        self.detail = detail
        self.index = index


class ChainError(LocalizedError, RuntimeError):
    """The chain could not be read, as a message key and its fields;
    ``str()`` is the English text."""


@dataclass(frozen=True)
class Progress:
    """What the node reports while it syncs one descriptor."""

    descriptor: int
    descriptors: int
    height: int
    percent: float


ProgressFn = Callable[[Progress], None]

# bdkpython's enum variants are nested classes that mypy does not see as
# instances of the enum.
ScanType = Any
RecoveryPoint = Any


def parse_peer(text: str, network: str) -> tuple[str, int]:
    """``IP``, ``IP:PORT`` or ``[IPv6]:PORT`` as ``(ip, port)``; the port
    defaults to the network's. Names and onion addresses are refused:
    bdkpython 3.1.1 only connects to IP addresses."""
    text = text.strip()
    host, port_text = text, ""
    if text.startswith("["):
        host, sep, rest = text[1:].partition("]")
        if not sep or (rest and not rest.startswith(":")):
            raise ChainError("cbf_peer_ip", peer=text)
        port_text = rest[1:]
    elif text.count(":") == 1:
        host, _, port_text = text.partition(":")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise ChainError("cbf_peer_ip", peer=text) from None
    if port_text:
        if not port_text.isdigit() or not 0 < int(port_text) < 65536:
            raise ChainError("cbf_peer_port", peer=text)
        port = int(port_text)
    else:
        port = DEFAULT_PORTS[network]
    return str(ip), port


def _ip(text: str) -> bdk.IpAddress:
    ip = ipaddress.ip_address(text)
    if isinstance(ip, ipaddress.IPv4Address):
        a, b, c, d = ip.packed
        return bdk.IpAddress.from_ipv4(a, b, c, d)
    p = ip.packed
    words = [int.from_bytes(p[i : i + 2], "big") for i in range(0, 16, 2)]
    return bdk.IpAddress.from_ipv6(*words)


def checkpoint_below(height: int) -> tuple[int, str] | None:
    """The latest known mainnet block below ``height``."""
    below = [c for c in MAIN_CHECKPOINTS if c[0] < height]
    return below[-1] if below else None


def recovery_start(descriptor: str, birthday: int | None) -> tuple[int, str]:
    """Where the first sync of a mainnet descriptor starts: one block before
    the activation its scripts need, or later if the birthday allows it."""
    default = TAPROOT_ACTIVATION if descriptor.startswith("tr(") else SEGWIT_ACTIVATION
    start = next(c for c in MAIN_CHECKPOINTS if c[0] == default)
    if birthday is not None:
        later = checkpoint_below(birthday)
        if later is not None and later[0] > start[0]:
            start = later
    return start


def _point(height: int, block_hash: str) -> RecoveryPoint:
    block = bdk.BlockId(height=height, hash=bdk.BlockHash.from_string(block_hash))
    return bdk.RecoveryPoint.OTHER(birthday=block)


def lookahead(stop_gap: int) -> int:
    """BDK's lookahead for a wallet synced by filters, and the scripts a
    recovery pass looks for past the revealed ones."""
    return 2 * stop_gap


@dataclass(frozen=True)
class CbfConfig:
    network: str
    peers: tuple[str, ...]
    stop_gap: int
    birthday: int | None
    data_dir: Path | None
    proxy: tuple[str, int] | None = None


def scan(
    wallets: Sequence[bdk.Wallet],
    persisters: Sequence[bdk.Persister],
    descriptors: Sequence[str],
    config: CbfConfig,
    progress: ProgressFn | None = None,
) -> None:
    """Sync every wallet, one after the other, and persist each."""
    for i, (wallet, persister, text) in enumerate(
        zip(wallets, persisters, descriptors, strict=True)
    ):

        def report(height: int, percent: float, i: int = i) -> None:
            if progress is not None:
                progress(Progress(i, len(wallets), height, percent))

        try:
            _scan_wallet(wallet, text, config, report)
        except NeedsRebuild as e:
            raise NeedsRebuild(e.detail, i) from None
        wallet.persist(persister)


def _scan_wallet(
    wallet: bdk.Wallet,
    descriptor: str,
    config: CbfConfig,
    report: Callable[[int, float], None],
) -> None:
    if wallet.latest_checkpoint().height > 0:
        try:
            _run(wallet, config, bdk.ScanType.SYNC(), report)  # type: ignore[no-untyped-call]
        except ChainError as e:
            if e.key != "cbf_sync_error":
                raise
            if config.network != "bitcoin":
                raise NeedsRebuild(str(e.fields.get("detail", ""))) from None
            # A reorg deeper than where the sync starts: once more from
            # further back, looking for the same scripts.
            scan_type = bdk.ScanType.RECOVERY(
                used_script_index=lookahead(config.stop_gap),
                checkpoint=_deep_start(wallet, descriptor, config.birthday),
            )
            _run(wallet, config, scan_type, report)
        return
    if config.network == "bitcoin":
        point = _point(*recovery_start(descriptor, config.birthday))
    else:
        point = bdk.RecoveryPoint.GENESIS_BLOCK()  # type: ignore[no-untyped-call]
    bound = lookahead(config.stop_gap)
    while True:
        before = _last_used(wallet)
        scan_type = bdk.ScanType.RECOVERY(used_script_index=bound, checkpoint=point)
        _run(wallet, config, scan_type, report)
        after = _last_used(wallet)
        if not _needs_another_pass(before, after, bound, config.stop_gap):
            return
        restart = _restart_point(wallet, after, config.stop_gap)
        if restart is not None and config.network == "bitcoin":
            point = _point(*restart)


def _deep_start(
    wallet: bdk.Wallet, descriptor: str, birthday: int | None
) -> RecoveryPoint:
    """Where a mainnet sync that did not connect starts again: the wallet's
    latest checkpoint at least ``REORG_RETRY_DEPTH`` blocks below its tip,
    or the first sync's start when there is none (then the wallet's chain is
    short, and inserting below it is cheap)."""
    limit = wallet.latest_checkpoint().height - REORG_RETRY_DEPTH
    for checkpoint in wallet.checkpoints():  # from the tip down
        if checkpoint.height <= limit:
            return _point(checkpoint.height, str(checkpoint.hash))
    return _point(*recovery_start(descriptor, birthday))


def _last_used(wallet: bdk.Wallet) -> dict[bdk.KeychainKind, int]:
    used: dict[bdk.KeychainKind, int] = {}
    for keychain in (bdk.KeychainKind.EXTERNAL, bdk.KeychainKind.INTERNAL):
        index = wallet.derivation_index(keychain)
        used[keychain] = -1 if index is None else index
    return used


def _needs_another_pass(
    before: Mapping[bdk.KeychainKind, int],
    after: Mapping[bdk.KeychainKind, int],
    bound: int,
    stop_gap: int,
) -> bool:
    """A pass looked for the scripts below ``bound`` past the last revealed
    one of each keychain (``before``, -1 when none; Kyoto counts it as 0).
    Another pass is needed when a used script came within the stop gap of
    that limit: the scripts past it were never looked for."""
    return any(
        after[k] > before[k] and after[k] + stop_gap >= max(before[k], 0) + bound
        for k in after
    )


def _restart_point(
    wallet: bdk.Wallet, last_used: Mapping[bdk.KeychainKind, int], stop_gap: int
) -> tuple[int, str] | None:
    """The wallet's checkpoint just below the first block that pays to one of
    the last ``stop_gap`` used scripts of a keychain. Wallets hand out their
    scripts in order, so the scripts after them appear from there on."""
    first: int | None = None
    for canonical in wallet.transactions():
        position = canonical.chain_position
        if not isinstance(position, bdk.ChainPosition.CONFIRMED):
            continue
        height = position.confirmation_block_time.block_id.height
        for output in canonical.transaction.output():
            found = wallet.derivation_of_spk(output.script_pubkey)
            if found is None:
                continue
            if found.index > last_used[found.keychain] - stop_gap and (
                first is None or height < first
            ):
                first = height
    if first is None:
        return None
    below = [c for c in wallet.checkpoints() if c.height < first]
    if not below:
        return None
    best = max(below, key=lambda c: c.height)
    return best.height, str(best.hash)


def _builder(config: CbfConfig, scan_type: ScanType) -> bdk.CbfBuilder:
    peers = [
        bdk.Peer(address=_ip(ip), port=port, v2_transport=False)
        for ip, port in (parse_peer(p, config.network) for p in config.peers)
    ]
    connections = min(2, len(peers)) if peers else 2
    builder = bdk.CbfBuilder()  # type: ignore[no-untyped-call]
    builder = builder.scan_type(scan_type).connections(connections)
    if peers:
        builder = builder.peers(peers).only_configured_peers()
    if config.proxy is not None:
        ip, port = config.proxy
        builder = builder.socks5_proxy(bdk.Socks5Proxy(address=_ip(ip), port=port))
    if config.data_dir is not None:
        make_private_dir(config.data_dir)
        builder = builder.data_dir(str(config.data_dir))
    return builder


def _run(
    wallet: bdk.Wallet,
    config: CbfConfig,
    scan_type: ScanType,
    report: Callable[[int, float], None],
) -> None:
    components = _builder(config, scan_type).build(wallet)
    components.node.run()
    try:
        update = asyncio.run(_update(components.client, report))
    finally:
        with contextlib.suppress(bdk.CbfError):  # it had stopped on its own
            components.client.shutdown()
    wallet.apply_update(update)


async def _update(
    client: bdk.CbfClient, report: Callable[[int, float], None]
) -> bdk.Update:
    state = {"handshake": False, "met": False, "last": time.monotonic()}
    warnings: list[str] = []
    detail = {"text": ""}

    async def infos() -> None:
        while True:
            info = await client.next_info()
            state["last"] = time.monotonic()
            if isinstance(info, bdk.Info.SUCCESSFUL_HANDSHAKE):
                state["handshake"] = True
            elif isinstance(info, bdk.Info.CONNECTIONS_MET):
                state["met"] = True
            elif isinstance(info, bdk.Info.PROGRESS):
                report(info.chain_height, info.filters_downloaded_percent)

    async def warns() -> None:
        while True:
            warning = await client.next_warning()
            if isinstance(warning, bdk.Warning.NO_COMPACT_FILTERS):
                warnings.append("no_filters")
            elif isinstance(warning, bdk.Warning.NEED_CONNECTIONS):
                warnings.append("need_connections")
            elif isinstance(warning, bdk.Warning.UNEXPECTED_SYNC_ERROR):
                warnings.append("sync_error")
                detail["text"] = str(warning.warning)

    start = time.monotonic()
    watchers = [asyncio.ensure_future(infos()), asyncio.ensure_future(warns())]
    update = asyncio.ensure_future(client.update())
    try:
        while True:
            done, _ = await asyncio.wait({update}, timeout=1.0)
            if done:
                try:
                    return update.result()
                except bdk.CbfError:
                    # The node stops when it cannot reach its only peers.
                    key = (
                        "cbf_no_filters" if "no_filters" in warnings else "cbf_no_peer"
                    )
                    if state["handshake"]:
                        key = "cbf_lost_peers"
                        if not state["met"] and "need_connections" in warnings:
                            # It talked to some peer but never had as many
                            # as it asked for, and gave up: too few of the
                            # peers it was given serve filters.
                            key = "cbf_few_peers"
                    if "sync_error" in warnings:
                        # It banned the peer: headers, filters or a block
                        # that did not fit its chain.
                        raise ChainError(
                            "cbf_sync_error", detail=detail["text"]
                        ) from None
                    raise ChainError(key, seconds=int(CONNECT_TIMEOUT)) from None
            now = time.monotonic()
            if not state["handshake"] and now - start > CONNECT_TIMEOUT:
                key = "cbf_no_filters" if "no_filters" in warnings else "cbf_no_peer"
                raise ChainError(key, seconds=int(CONNECT_TIMEOUT))
            if now - float(state["last"]) > STALL_TIMEOUT:
                raise ChainError("cbf_stalled", seconds=int(STALL_TIMEOUT))
    finally:
        for task in (*watchers, update):
            task.cancel()
        await asyncio.gather(*watchers, update, return_exceptions=True)
