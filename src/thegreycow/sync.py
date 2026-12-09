"""Chain sync with BDK.

A TheGreyCow wallet watches one or more public two-path descriptors
(``.../<0;1>/*``): Wasabi, for instance, has a SegWit and a Taproot account.
Each descriptor is a BDK wallet with its own SQLite file in the data
directory; their transactions are merged by txid and converted to the wallet
model by ``detect.convert``. Descriptors with private keys are refused.

The chain comes from Electrum (v0.2) or, without an Electrum server, from
compact block filters (``thegreycow.cbf``, v1.0). An Electrum sync is a full
scan with a generous stop gap, because coinjoin clients reveal many addresses
at once and a sync of only the revealed scripts would miss new coinjoin
outputs. The same stop gap is BDK's lookahead, which is what the filters
look for past the revealed scripts.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path

import bdkpython as bdk

from thegreycow import cbf, net
from thegreycow.bdkstate import StorePersistence
from thegreycow.core import (
    ChainInput,
    ChainOutput,
    ChainTx,
    Converted,
    SyncWarningKind,
    convert,
    founders_of,
)
from thegreycow.errors import LocalizedError
from thegreycow.store import CoinjoinStatus, Store

NETWORKS: Mapping[str, bdk.Network] = {
    "bitcoin": bdk.Network.BITCOIN,
    "testnet": bdk.Network.TESTNET,
    "testnet4": bdk.Network.TESTNET4,
    "signet": bdk.Network.SIGNET,
    "regtest": bdk.Network.REGTEST,
}
DEFAULT_STOP_GAP = 200
_PRIVATE = re.compile(r"(?<![A-Za-z0-9])[xtuvyzUVYZ]prv[1-9A-HJ-NP-Za-km-z]{20,}")
_MAIN_KEY = re.compile(r"(?<![A-Za-z0-9])[xyzYZ]pub[1-9A-HJ-NP-Za-km-z]{20,}")
_TEST_KEY = re.compile(r"(?<![A-Za-z0-9])[tuvUV]pub[1-9A-HJ-NP-Za-km-z]{20,}")


class DescriptorError(LocalizedError, ValueError):
    """A descriptor or key the user gave is not usable, as a message key and
    its fields; ``str()`` is the English text."""


def network_kind(network: str) -> bdk.NetworkKind:
    return bdk.NetworkKind.MAIN if network == "bitcoin" else bdk.NetworkKind.TEST


def parse_descriptor(text: str, network: str) -> bdk.Descriptor:
    """A public two-path descriptor, or ``DescriptorError``."""
    if network not in NETWORKS:
        raise DescriptorError("desc_unknown_network", network=network)
    if _PRIVATE.search(text):
        raise DescriptorError("desc_private")
    # BDK only says "invalid descriptor" when the keys are of another network.
    if network == "bitcoin" and _TEST_KEY.search(text):
        raise DescriptorError("desc_test_keys")
    if network != "bitcoin" and _MAIN_KEY.search(text):
        raise DescriptorError("desc_main_keys", network=network)
    try:
        desc = bdk.Descriptor(text, network_kind(network))
    except Exception as exc:  # BDK raises its own error types
        raise DescriptorError("desc_invalid", error=exc) from None
    if desc.to_string_with_secret() != str(desc):
        raise DescriptorError("desc_private")
    if not desc.is_multipath():
        raise DescriptorError("desc_two_path")
    return desc


def pick_descriptors(text: str) -> tuple[tuple[str, ...], int]:
    """The descriptors pasted in ``text``, one per line, and how many were
    left out. Lines starting with ``#`` are comments (Sparrow's export has
    them). When there are two-path descriptors, the single-path ones are left
    out: Sparrow exports the receive and change halves after the two-path
    one, and they would add the same coins twice."""
    found = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    multipath = tuple(d for d in found if ";" in d)
    if multipath:
        return multipath, len(found) - len(multipath)
    return tuple(found), 0


class SourceKind(StrEnum):
    ELECTRUM = "electrum"
    CBF = "cbf"


@dataclass(frozen=True)
class ChainConfig:
    """How a data directory reads the chain. Without an Electrum server it
    reads compact block filters from ``peers`` (none: the DNS seeds),
    starting at ``birthday`` on mainnet. ``proxy`` and ``clearnet`` follow
    ``thegreycow.net``."""

    descriptors: tuple[str, ...]
    network: str
    electrum: str | None = None
    stop_gap: int = DEFAULT_STOP_GAP
    peers: tuple[str, ...] = ()
    birthday: int | None = None
    proxy: str = net.AUTO
    clearnet: bool = False

    @property
    def source(self) -> SourceKind:
        return SourceKind.ELECTRUM if self.electrum else SourceKind.CBF


class ChainSource:
    """The BDK wallets of a data directory and their chain source."""

    def __init__(self, store: Store | None, config: ChainConfig) -> None:
        """BDK's state goes into ``store`` when it is encrypted, and into
        ``bdk-N.sqlite`` next to a plain store of v0.2 to v0.6; with
        ``store=None`` it stays in memory (tests)."""
        self.config = config
        self._store = store
        self.cbf_dir = None if store is None else store.path.parent / "cbf"
        self.network = NETWORKS[config.network]
        self.network_kind = network_kind(config.network)
        self._lookahead = (
            cbf.lookahead(config.stop_gap)
            if config.source is SourceKind.CBF
            else config.stop_gap
        )
        self.route: net.Route | None = None
        self._persisters: list[bdk.Persister] = []
        self.wallets: list[bdk.Wallet] = []
        for i in range(len(config.descriptors)):
            wallet, persister = self._open(i)
            self._persisters.append(persister)
            self.wallets.append(wallet)
        self._client: bdk.ElectrumClient | None = None

    def _open(self, i: int) -> tuple[bdk.Wallet, bdk.Persister]:
        """The BDK wallet of descriptor ``i``, loaded or made empty."""
        text = self.config.descriptors[i]
        desc = parse_descriptor(text, self.config.network)
        store = self._store
        if store is None:
            exists, persister = False, bdk.Persister.new_in_memory()
        elif store.encrypted:
            own = StorePersistence(store, text)
            exists, persister = own.exists(), bdk.Persister.custom(own)
        else:
            path = self._plain_path(i)
            exists = path.exists()
            persister = bdk.Persister.new_sqlite(str(path))
        if exists:
            receive, change = desc.to_single_descriptors()
            wallet = bdk.Wallet.load(receive, change, persister, self._lookahead)
        else:
            wallet = bdk.Wallet.create_from_two_path_descriptor(
                desc, self.network, persister, self._lookahead
            )
            wallet.persist(persister)
        return wallet, persister

    def _plain_path(self, i: int) -> Path:
        assert self._store is not None
        return self._store.path.parent / f"bdk-{i}.sqlite"

    def _rebuild(self, i: int) -> None:
        """Forget BDK's state of descriptor ``i`` and make it empty. It is
        all read from the chain (TheGreyCow reveals no addresses and adds no
        transactions to it), so the next scan finds it again."""
        store = self._store
        if store is not None and store.encrypted:
            store.delete_bdk_changesets(self.config.descriptors[i])
        elif store is not None:
            # Let go of the old wallet's database before removing it.
            empty = bdk.Persister.new_in_memory()
            self._persisters[i] = empty
            self.wallets[i] = bdk.Wallet.create_from_two_path_descriptor(
                parse_descriptor(self.config.descriptors[i], self.config.network),
                self.network,
                empty,
                self._lookahead,
            )
            self._plain_path(i).unlink(missing_ok=True)
        self.wallets[i], self._persisters[i] = self._open(i)

    @property
    def client(self) -> bdk.ElectrumClient:
        if self._client is None:
            url = self.config.electrum
            assert url
            plan = net.electrum_plan(url, self.config.proxy, self.config.clearnet)
            self.route = plan.route
            if plan.proxy is None:
                self._client = bdk.ElectrumClient(url)
            else:
                proxy = net.format_address(*plan.proxy)
                self._client = bdk.ElectrumClient(url, socks5=proxy)
        return self._client

    def scan(self, progress: cbf.ProgressFn | None = None) -> int:
        """Sync every descriptor. Returns the tip height."""
        if self.config.source is SourceKind.CBF:
            plan = net.cbf_plan(
                self.config.peers, self.config.network, self.config.proxy
            )
            self.route = plan.route
            config = cbf.CbfConfig(
                network=self.config.network,
                peers=plan.peers,
                stop_gap=self.config.stop_gap,
                birthday=self.config.birthday,
                data_dir=self.cbf_dir,
                proxy=plan.proxy,
            )
            rebuilt: set[int] = set()
            while True:
                try:
                    cbf.scan(
                        self.wallets,
                        self._persisters,
                        self.config.descriptors,
                        config,
                        progress,
                    )
                    return self.tip_height()
                except cbf.NeedsRebuild as e:
                    # A reorg deeper than where a sync starts, off mainnet.
                    if e.index in rebuilt:
                        raise cbf.ChainError(
                            "cbf_sync_error", detail=e.detail
                        ) from None
                    rebuilt.add(e.index)
                    self._rebuild(e.index)
        for wallet, persister in zip(self.wallets, self._persisters, strict=True):
            request = wallet.start_full_scan().build()
            update = self.client.full_scan(request, self.config.stop_gap, 25, True)
            wallet.apply_update(update)
            wallet.persist(persister)
        return self.tip_height()

    def persist(self) -> None:
        for wallet, persister in zip(self.wallets, self._persisters, strict=True):
            wallet.persist(persister)

    def tip_height(self) -> int:
        return max(w.latest_checkpoint().height for w in self.wallets)

    def is_mine(self, script: bdk.Script) -> bool:
        return any(w.is_mine(script) for w in self.wallets)

    def keychain_of(self, script: bdk.Script) -> bdk.KeychainKind | None:
        """The branch (receive or change) of one of our scripts."""
        for wallet in self.wallets:
            found = wallet.derivation_of_spk(script)
            if found is not None:
                return found.keychain
        return None

    def chain_txs(self) -> list[ChainTx]:
        seen: dict[str, ChainTx] = {}
        for wallet in self.wallets:
            for canonical in wallet.transactions():
                tx = canonical.transaction
                txid = str(tx.compute_txid())
                if txid not in seen:
                    seen[txid] = self._chain_tx(txid, tx, canonical.chain_position)
        return list(seen.values())

    def _chain_tx(
        self, txid: str, tx: bdk.Transaction, position: bdk.ChainPosition
    ) -> ChainTx:
        inputs = tuple(
            ChainInput(str(i.previous_output.txid), i.previous_output.vout)
            for i in tx.input()
        )
        outputs = tuple(
            ChainOutput(
                vout=vout,
                amount=o.value.to_sat(),
                own=self.is_mine(o.script_pubkey),
                address=self._address(o.script_pubkey),
            )
            for vout, o in enumerate(tx.output())
        )
        height: int | None = None
        seen = 0
        if isinstance(position, bdk.ChainPosition.CONFIRMED):
            height = position.confirmation_block_time.block_id.height
        elif isinstance(position, bdk.ChainPosition.UNCONFIRMED):
            seen = position.timestamp or 0
        return ChainTx(txid, inputs, outputs, height, seen)

    def _address(self, script: bdk.Script) -> str | None:
        try:
            return str(bdk.Address.from_script(script, self.network))
        except Exception:  # OP_RETURN and other scripts without an address
            return None


@dataclass(frozen=True)
class SyncReport:
    converted: Converted
    new_candidates: tuple[str, ...]
    tip_height: int
    route: net.Route | None = None
    """How the chain was reached (``None``: not read, as in tests)."""


def check_config(config: ChainConfig) -> None:
    """``DescriptorError`` or ``cbf.ChainError`` for what cannot work."""
    for text in config.descriptors:
        parse_descriptor(text, config.network)
    for peer in config.peers:
        cbf.parse_peer(peer, config.network)
    if config.electrum and (config.peers or config.birthday is not None):
        raise cbf.ChainError("cbf_with_electrum")
    if config.birthday is not None and config.birthday < 0:
        raise cbf.ChainError("cbf_birthday", birthday=config.birthday)
    if net.parse_proxy(config.proxy) != config.proxy:
        raise cbf.ChainError("net_proxy", proxy=config.proxy)
    if config.electrum:
        net.electrum_host(config.electrum)
    elif config.clearnet:
        raise cbf.ChainError("net_clearnet_electrum_only")


def save_config(store: Store, config: ChainConfig) -> None:
    check_config(config)
    raw: dict[str, object] = {
        "descriptors": list(config.descriptors),
        "network": config.network,
        "source": config.source.value,
        "stop_gap": config.stop_gap,
        "proxy": config.proxy,
    }
    if config.source is SourceKind.ELECTRUM:
        raw["electrum"] = config.electrum
        raw["clearnet"] = config.clearnet
    else:
        raw["peers"] = list(config.peers)
        raw["birthday"] = config.birthday
    store.set_json("chain", raw)


def load_config(store: Store) -> ChainConfig | None:
    """The chain configuration; v0.2 to v0.6 only knew Electrum."""
    raw = store.get_json("chain")
    if raw is None:
        return None
    source = SourceKind(raw.get("source", SourceKind.ELECTRUM.value))
    birthday = raw.get("birthday")
    return ChainConfig(
        descriptors=tuple(raw["descriptors"]),
        network=raw["network"],
        electrum=raw["electrum"] if source is SourceKind.ELECTRUM else None,
        stop_gap=int(raw.get("stop_gap", DEFAULT_STOP_GAP)),
        peers=tuple(raw.get("peers", ())),
        birthday=None if birthday is None else int(birthday),
        proxy=str(raw.get("proxy", net.AUTO)),
        clearnet=bool(raw.get("clearnet", False)),
    )


def apply_chain(store: Store, chain: Sequence[ChainTx], tip_height: int) -> SyncReport:
    """Convert ``chain`` with what the store knows and save the result."""
    previous = store.load_wallet()
    candidates = store.candidates()
    confirmed = {
        txid: c.coordinator
        for txid, c in candidates.items()
        if c.status is CoinjoinStatus.CONFIRMED
    }
    rejected = {
        txid for txid, c in candidates.items() if c.status is CoinjoinStatus.REJECTED
    }
    converted = convert(
        chain,
        confirmed=confirmed,
        rejected=rejected,
        founders=previous.founders,
        labelled=founders_of(previous),
        settings=previous.settings,
        tip_height=tip_height,
    )
    store.save_wallet(converted.wallet)
    new = store.add_candidates(converted.candidates)
    labelled = {
        t.id
        for t in store.load().wallet.transactions
        if t.incoming is not None and t.incoming.founder is not None
    }
    warnings = tuple(
        w
        for w in converted.warnings
        if not (w.kind is SyncWarningKind.PAYJOIN_RECEIVED and w.txid in labelled)
    )
    converted = replace(converted, warnings=warnings)
    return SyncReport(converted, tuple(new), tip_height)


def sync(store: Store, progress: cbf.ProgressFn | None = None) -> SyncReport:
    config = load_config(store)
    if config is None:
        raise DescriptorError("desc_none")
    source = ChainSource(store, config)
    tip = source.scan(progress)
    report = apply_chain(store, source.chain_txs(), tip)
    return replace(report, route=source.route)
