"""The environment of the manual walkthrough.

In the walkthrough (regtest/README.md, "Manual walkthrough of the app") the
person only uses Sparrow or Wasabi, and ``tgc gui``. This script plays
everyone else: the exchange or the seller who pays to the person's
addresses, the shop that gets paid, the miners and the other participants
of a coinjoin. It holds no key of the person's wallet.

    uv run python regtest/walkthrough.py pay <address>:<sats> [<address>:<sats> ...]
    uv run python regtest/walkthrough.py address
    uv run python regtest/walkthrough.py mine [blocks]
    uv run python regtest/walkthrough.py wasabi-gui
    uv run python regtest/walkthrough.py peers
    uv run python regtest/walkthrough.py wait-round

``pay`` sends one transaction with every output given (one withdrawal to
several addresses, like an exchange can do) and mines it. ``address`` prints
an address of someone else, to pay to. ``mine`` confirms what is in the
mempool, like a payment broadcast from Sparrow.

``wasabi-gui`` opens the Wasabi desktop GUI built by ``make wasabi-gui``,
set up for the stack (node, coordinator, regtest, no Tor), as if the person
had it installed. ``peers`` creates two other participants on the ``bob``
and ``carol`` daemons, funds them and starts their coinjoin. ``wait-round``
waits for a round with coins that are not the peers' (the person's: the
script knows the peers' coins, not the person's), mines it and stops the
peers. Rounds of the peers alone are mined on the way.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from harness import SATS_PER_BTC, BitcoinCore, WasabiWallet, wait_until

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "thegreycow"
GUI_DIR = Path(os.environ.get("WASABI_GUI", CACHE / "wasabi-gui"))
GUI_DATA = CACHE / "wasabi-gui-data"
PEERS_FILE = CACHE / "walkthrough-peers.json"
PEER_COINS = (10_000_000, 8_000_000, 5_000_000)
"""What each peer receives, in one transaction: three coins to mix. Rounds
need coins of millions of sats: with the stack's fee rate, smaller ones leave
no output denomination."""
GUI_ARGS = (
    "--network=regtest",
    "--usetor=false",
    "--bitcoinrpcuri=http://127.0.0.1:18443",
    "--bitcoinrpccredentialstring=tgc:tgc",
    "--coordinatoruri=http://127.0.0.1:37126/",
    "--feerateestimationprovider=None",
    "--exchangerateprovider=None",
    "--downloadnewversion=false",
    "--maxcoinjoinminingfeerate=1000",
)
"""The daemons' settings (regtest/wasabi/entrypoint.sh), for the GUI."""


def parse_output(text: str) -> tuple[str, int]:
    address, sep, sats = text.rpartition(":")
    if not sep or not address or not sats.isdigit() or int(sats) <= 0:
        raise argparse.ArgumentTypeError(f"expected <address>:<sats>, got {text!r}")
    return address, int(sats)


def pay(outputs: list[tuple[str, int]]) -> int:
    addresses = [a for a, _ in outputs]
    if len(set(addresses)) != len(addresses):
        print("An address appears twice: give each one once.", file=sys.stderr)
        return 2
    core = BitcoinCore()
    core.fund_miner()
    txid = core.miner.call(
        "sendmany", "", {a: sats / SATS_PER_BTC for a, sats in outputs}
    )
    core.mine(1)
    total = sum(sats for _, sats in outputs)
    print(f"Paid {total} sats to {len(outputs)} address(es) in one transaction.")
    print(f"Mined: {txid}")
    return 0


def address() -> int:
    core = BitcoinCore()
    core.ensure_miner()
    print(core.miner.call("getnewaddress"))
    return 0


def mine(blocks: int) -> int:
    BitcoinCore().mine(blocks)
    print(f"Mined {blocks} block(s).")
    return 0


def wasabi_gui(rpc_port: int | None) -> int:
    binary = GUI_DIR / "WalletWasabi.Fluent.Desktop"
    if not binary.exists():
        print(
            f"No Wasabi GUI in {GUI_DIR}: run make wasabi-gui first.", file=sys.stderr
        )
        return 2
    GUI_DATA.mkdir(parents=True, exist_ok=True)
    # The GUI's JSON-RPC server would take 37128, alice's port. Only the
    # automated test of the walkthrough turns it on, on a port of its own.
    rpc = (
        [
            "--jsonrpcserverenabled=true",
            "--jsonrpcuser=tgc",
            "--jsonrpcpassword=tgc",
            f"--jsonrpcserverprefixes=http://127.0.0.1:{rpc_port}/",
        ]
        if rpc_port
        else ["--jsonrpcserverenabled=false"]
    )
    args = [str(binary), f"--datadir={GUI_DATA}", *GUI_ARGS, *rpc]
    print(f"Wasabi GUI on regtest, data in {GUI_DATA}. Close it to stop.")
    os.chdir(GUI_DIR)
    os.execv(str(binary), args)
    return 0  # not reached


def peers() -> int:
    core = BitcoinCore()
    core.fund_miner()
    wallets = [WasabiWallet.create(d, f"peer-{d}") for d in ("bob", "carol")]
    for w in wallets:
        addresses = [w.new_address("peer") for _ in PEER_COINS]
        pairs = zip(addresses, PEER_COINS, strict=True)
        amounts = {a: sats / SATS_PER_BTC for a, sats in pairs}
        core.miner.call("sendmany", "", amounts)
    core.mine(1)
    for w in wallets:
        wait_until(
            lambda w=w: len(w.unspent()) == len(PEER_COINS),  # type: ignore[misc]
            120,
            f"{w.name} to see its coins",
        )
        w.start_coinjoin()
    PEERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    state = [{"daemon": w.daemon, "name": w.name} for w in wallets]
    PEERS_FILE.write_text(json.dumps(state), encoding="utf-8")
    names = ", ".join(w.name for w in wallets)
    print(f"Two peers ({names}) with {len(PEER_COINS)} coins each, mixing.")
    return 0


def _peer_wallets() -> list[WasabiWallet]:
    state = json.loads(PEERS_FILE.read_text(encoding="utf-8"))
    return [WasabiWallet(p["daemon"], p["name"]) for p in state]


def wait_round(timeout: float) -> int:
    if not PEERS_FILE.exists():
        print("No peers: run peers first.", file=sys.stderr)
        return 2
    core = BitcoinCore()
    wallets = _peer_wallets()
    theirs: set[tuple[str, int]] = set()
    print("Waiting for a round with your coins (a few minutes)...")
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            for w in wallets:
                theirs |= {(c["txid"], c["index"]) for c in w.coins()}
            for txid in core.node.call("getrawmempool"):
                spent = {(i["txid"], i["vout"]) for i in core.raw_tx(txid)["vin"]}
                if not spent & theirs:
                    continue  # not a round of the peers
                core.mine(1)
                if spent - theirs:
                    print(f"Round with your coins mined: {txid}")
                    return 0
                print(f"A round of the peers alone was mined ({txid}); still waiting.")
                break
            time.sleep(5)
    finally:
        for w in wallets:
            w.stop_coinjoin()
    print(
        "No round with your coins: is the coinjoin started in Wasabi?", file=sys.stderr
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pay", help="pay to the given addresses in one transaction")
    p.add_argument("outputs", nargs="+", type=parse_output, metavar="ADDRESS:SATS")
    sub.add_parser("address", help="an address of someone else, to pay to")
    m = sub.add_parser("mine", help="mine blocks")
    m.add_argument("blocks", type=int, nargs="?", default=1)
    g = sub.add_parser("wasabi-gui", help="open the Wasabi GUI set up for the stack")
    g.add_argument("--rpc-port", type=int, help=argparse.SUPPRESS)
    sub.add_parser("peers", help="two other coinjoin participants, mixing")
    r = sub.add_parser("wait-round", help="mine the next round with your coins")
    r.add_argument("--timeout", type=float, default=900, help="seconds")
    args = parser.parse_args(argv)
    if args.command == "pay":
        return pay(args.outputs)
    if args.command == "address":
        return address()
    if args.command == "wasabi-gui":
        return wasabi_gui(args.rpc_port)
    if args.command == "peers":
        return peers()
    if args.command == "wait-round":
        return wait_round(args.timeout)
    return mine(args.blocks)


if __name__ == "__main__":
    sys.exit(main())
