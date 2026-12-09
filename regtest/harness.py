"""Clients for the regtest stack (compose.yaml): Bitcoin Core, Wasabi, Electrum.

Only the integration tests and the regtest scripts use this module. The Wasabi
daemons hold the only keys of the environment; TheGreyCow sees their wallets
through public descriptors, as it would see a real one.
"""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

ELECTRUM_URL = "tcp://127.0.0.1:50001"
BITCOIN_RPC = "http://127.0.0.1:18443"
WASABI_PORTS = {"alice": 37128, "bob": 37129, "carol": 37130, "dave": 37131}
CREDENTIALS = ("tgc", "tgc")
"""Fixed test credentials of the regtest stack (never used outside it)."""

SATS_PER_BTC = 100_000_000


class RpcError(RuntimeError):
    pass


class JsonRpc:
    def __init__(self, url: str, timeout: float = 60) -> None:
        self.url = url
        self.timeout = timeout
        token = base64.b64encode(":".join(CREDENTIALS).encode()).decode()
        self._auth = f"Basic {token}"

    def call(self, method: str, *params: Any, **named: Any) -> Any:
        body = {
            "jsonrpc": "2.0",
            "id": uuid.uuid4().hex,
            "method": method,
            "params": named if named else list(params),
        }
        request = urllib.request.Request(
            self.url,
            data=json.dumps(body).encode(),
            headers={"Authorization": self._auth, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                reply = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            # Bitcoin Core answers RPC errors with HTTP 500 and a JSON body.
            reply = json.loads(exc.read() or b"{}")
        if reply.get("error"):
            raise RpcError(f"{method}: {reply['error']}")
        return reply.get("result")


class BitcoinCore:
    """The node, with a ``miner`` wallet that funds everything else."""

    def __init__(self) -> None:
        self.node = JsonRpc(BITCOIN_RPC)
        self.miner = JsonRpc(f"{BITCOIN_RPC}/wallet/miner")

    def ensure_miner(self) -> None:
        loaded = self.node.call("listwallets")
        if "miner" in loaded:
            return
        try:
            self.node.call("loadwallet", "miner")
        except RpcError:
            self.node.call("createwallet", "miner")

    def height(self) -> int:
        return int(self.node.call("getblockcount"))

    def mine(self, blocks: int = 1) -> list[str]:
        address = self.miner.call("getnewaddress")
        return list(self.node.call("generatetoaddress", blocks, address))

    def fund_miner(self) -> None:
        """Mature coinbase so the miner can pay."""
        self.ensure_miner()
        if self.miner.call("getbalance") < 10:
            self.mine(101)

    def send(self, address: str, sats: int) -> str:
        return str(self.miner.call("sendtoaddress", address, sats / SATS_PER_BTC))

    def raw_tx(self, txid: str) -> dict[str, Any]:
        result: dict[str, Any] = self.node.call("getrawtransaction", txid, True)
        return result


@dataclass(frozen=True)
class Account:
    name: str
    """``segwit`` or ``taproot``."""
    xpub: str
    path: str
    """Account path as Wasabi prints it, ``m/84'/0'/0'``."""


class WasabiWallet:
    """One wallet of a Wasabi daemon, through its JSON-RPC."""

    def __init__(self, daemon: str, name: str) -> None:
        port = WASABI_PORTS[daemon]
        self.daemon = daemon
        self.name = name
        self.root = JsonRpc(f"http://127.0.0.1:{port}/")
        self.rpc = JsonRpc(f"http://127.0.0.1:{port}/{name}")
        self.mnemonic: str | None = None
        """Kept in memory only, for the test signer. Never printed."""

    @classmethod
    def create(cls, daemon: str, prefix: str | None = None) -> WasabiWallet:
        name = f"{prefix or daemon}-{uuid.uuid4().hex[:8]}"
        wallet = cls(daemon, name)
        wallet.mnemonic = str(wallet.root.call("createwallet", name, ""))
        wallet.root.call("loadwallet", name)
        wait_until(lambda: wallet.info().get("loaded") is True, 120, "wallet loaded")
        return wallet

    def info(self) -> dict[str, Any]:
        result: dict[str, Any] = self.rpc.call("getwalletinfo")
        return result

    def accounts(self) -> list[Account]:
        return [
            Account(name=a["name"], xpub=a["publicKey"], path=a["keyPath"])
            for a in self.info()["accounts"]
        ]

    def descriptors(self) -> list[str]:
        """Public two-path descriptors (receive and change) of every account."""
        info = self.info()
        fingerprint = info["masterKeyFingerprint"]
        result = []
        for acc in self.accounts():
            origin = acc.path.removeprefix("m/").replace("'", "h")
            key = f"[{fingerprint}/{origin}]{acc.xpub}/<0;1>/*"
            result.append(f"wpkh({key})" if acc.name == "segwit" else f"tr({key})")
        return result

    def signers(self) -> list[Any]:
        """BDK wallets with the private keys of each account (test signer).

        The order matches ``descriptors()``. BDK does not parse private
        multipath descriptors with hardened steps, so each signer gets its
        receive and change descriptors separately.
        """
        import bdkpython as bdk

        if self.mnemonic is None:
            raise RuntimeError("only wallets created by this harness can sign")
        root = bdk.DescriptorSecretKey(
            bdk.NetworkKind.TEST, bdk.Mnemonic.from_string(self.mnemonic), None
        )
        result = []
        for acc in self.accounts():
            path = acc.path.replace("'", "h")
            key = str(root.derive(bdk.DerivationPath(path)))
            kind = "wpkh" if acc.name == "segwit" else "tr"
            receive, change = (
                bdk.Descriptor(f"{kind}({key}/{branch}/*)", bdk.NetworkKind.TEST)
                for branch in (0, 1)
            )
            result.append(
                bdk.Wallet(
                    receive, change, bdk.Network.REGTEST, bdk.Persister.new_in_memory()
                )
            )
        return result

    def new_address(self, label: str = "deposit", taproot: bool = False) -> str:
        return str(self.rpc.call("getnewaddress", label, taproot)["address"])

    def unspent(self) -> list[dict[str, Any]]:
        return list(self.rpc.call("listunspentcoins"))

    def coins(self) -> list[dict[str, Any]]:
        """Every coin, spent or not, with its anonymity score."""
        return list(self.rpc.call("listcoins"))

    def start_coinjoin(self) -> None:
        self.rpc.call("startcoinjoin", stopWhenAllMixed=False, overridePlebStop=True)

    def stop_coinjoin(self) -> None:
        self.rpc.call("stopcoinjoin")

    def exclude(self, txid: str, index: int, exclude: bool = True) -> None:
        # Positional: the server's parameter is named ``n``, not ``index``.
        self.rpc.call("excludefromcoinjoin", txid, index, exclude)

    def send(
        self,
        address: str,
        sats: int,
        coins: list[tuple[str, int]],
        *,
        subtract_fee: bool = False,
        fee_rate: int = 2,
    ) -> str:
        """Pay ``sats`` spending exactly ``coins`` (``(txid, index)``)."""
        payments = [
            {
                "sendto": address,
                "amount": sats,
                "label": "payment",
                "subtractFee": subtract_fee,
            }
        ]
        outpoints = [{"transactionid": t, "index": i} for t, i in coins]
        result = self.rpc.call(
            "send", payments=payments, coins=outpoints, feeRate=fee_rate, password=""
        )
        return str(result["txid"])


def run_round(
    core: BitcoinCore, wallets: list[WasabiWallet], timeout: float = 600
) -> str:
    """Coinjoin the wallets until one round with all of them is broadcast,
    then mine it. Returns the txid of the round."""
    before = {w.name: {(c["txid"], c["index"]) for c in w.unspent()} for w in wallets}
    for w in wallets:
        w.start_coinjoin()
    found: list[str] = []

    def broadcast() -> bool:
        for txid in core.node.call("getrawmempool"):
            tx = core.raw_tx(txid)
            spent = {(i["txid"], i["vout"]) for i in tx["vin"]}
            if all(spent & coins for coins in before.values()):
                found.append(txid)
                return True
        return False

    try:
        wait_until(broadcast, timeout, "a coinjoin with every wallet", every=5)
    finally:
        for w in wallets:
            w.stop_coinjoin()
    core.mine(1)
    txid = found[0]
    for w in wallets:
        wait_until(_sees(w, txid), 120, f"{w.name} to see the round")
    return txid


def _sees(wallet: WasabiWallet, txid: str) -> Callable[[], bool]:
    return lambda: any(c["txid"] == txid for c in wallet.unspent())


def wait_until(
    check: Callable[[], bool], timeout: float, what: str, every: float = 2
) -> None:
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except (RpcError, OSError) as exc:
            last = exc
        time.sleep(every)
    raise TimeoutError(f"timed out waiting for {what}" + (f" ({last})" if last else ""))


def stack_is_up() -> bool:
    try:
        BitcoinCore().node.call("getblockcount")
        for port in WASABI_PORTS.values():
            JsonRpc(f"http://127.0.0.1:{port}/", timeout=5).call("listwallets")
    except (RpcError, OSError):
        return False
    return True
