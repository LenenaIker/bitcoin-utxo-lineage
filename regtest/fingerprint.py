"""Transaction fingerprint: TheGreyCow's PSBT against Wasabi's own spend.

From one Wasabi 2.8.5 wallet on regtest it makes ``--count``
payments with change built by Wasabi (``send`` over its RPC) and as many
built by TheGreyCow (``psbt.build``, signed with the test signer), each with
two inputs, and compares the fields an observer of the chain sees: version,
``nLockTime``, ``nSequence`` of each input, the position of the payment and
of the change, the change's script type and the fee rate.

    PYTHONPATH=regtest uv run python regtest/fingerprint.py --count 10

Needs the stack (``make regtest-up``). Writes one JSON line per transaction
and a summary to ``--out``.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from harness import ELECTRUM_URL, BitcoinCore, WasabiWallet, wait_until

from thegreycow.core.privacy.params import STANDARD
from thegreycow.core.select import SpendRequest, select_coins
from thegreycow.core.select.fees import descriptor_type
from thegreycow.psbt import build
from thegreycow.store import Store
from thegreycow.sync import ChainConfig, ChainSource, save_config, sync

AMOUNT = 300_000
"""Each payment; two deposits of 200,000 make it need both, with change."""
DEPOSIT = 200_000
FEERATE = 2


def describe(
    core: BitcoinCore, txid: str, wallet_addresses: set[str], height: int
) -> dict[str, Any]:
    """``height``: the tip when the transaction was built."""
    tx = core.raw_tx(txid)
    value_in = 0
    for vin in tx["vin"]:
        prev = core.raw_tx(vin["txid"])
        value_in += round(prev["vout"][vin["vout"]]["value"] * 100_000_000)
    outs = tx["vout"]
    value_out = sum(round(o["value"] * 100_000_000) for o in outs)
    own = [
        i
        for i, o in enumerate(outs)
        if o["scriptPubKey"].get("address") in wallet_addresses
    ]
    change = own[0] if own else None
    payment = next(i for i in range(len(outs)) if i != change)
    fee = value_in - value_out
    return {
        "txid": txid,
        "version": tx["version"],
        "locktime": tx["locktime"],
        "locktime_vs_height": tx["locktime"] - height if tx["locktime"] else None,
        "sequences": [f"{v['sequence']:#010x}" for v in tx["vin"]],
        "inputs": len(tx["vin"]),
        "outputs": len(outs),
        "payment_index": payment,
        "change_index": change,
        "change_type": outs[change]["scriptPubKey"]["type"]
        if change is not None
        else None,
        "input_types": [
            core.raw_tx(v["txid"])["vout"][v["vout"]]["scriptPubKey"]["type"]
            for v in tx["vin"]
        ],
        "bip69_inputs": _bip69_inputs(tx),
        "bip69_outputs": _bip69_outputs(tx),
        "change_larger": (
            outs[change]["value"] > outs[payment]["value"]
            if change is not None
            else None
        ),
        "fee": fee,
        "vsize": tx["vsize"],
        "feerate": round(fee / tx["vsize"], 3),
    }


def _bip69_inputs(tx: dict[str, Any]) -> bool:
    """Inputs sorted by txid (as displayed, big-endian) and then vout."""
    keys = [(v["txid"], v["vout"]) for v in tx["vin"]]
    return keys == sorted(keys)


def _bip69_outputs(tx: dict[str, Any]) -> bool:
    """Outputs sorted by amount and then by scriptPubKey."""
    keys = [(o["value"], o["scriptPubKey"]["hex"]) for o in tx["vout"]]
    return keys == sorted(keys)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument(
        "--out", type=Path, default=Path("regtest/results-v1.0/fingerprint.json")
    )
    parser.add_argument("--data", type=Path, default=Path("/tmp/tgc-fingerprint"))
    args = parser.parse_args()

    core = BitcoinCore()
    core.fund_miner()
    wasabi = WasabiWallet.create("carol", "fingerprint")
    deposits = 6 * args.count
    for i in range(deposits):
        core.send(wasabi.new_address(taproot=i % 2 == 1), DEPOSIT)
    core.mine(1)
    wait_until(lambda: len(wasabi.unspent()) == deposits, 180, "deposits")

    config = ChainConfig(tuple(wasabi.descriptors()), "regtest", ELECTRUM_URL, 200)
    args.data.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    with Store.open_dir(args.data / "store") as store:
        save_config(store, config)
        wait_until(
            lambda: len(sync(store).converted.wallet.unspent()) == deposits,
            180,
            "sync",
        )
        for coin in store.load_wallet().unspent():
            store.upsert_label(
                {"type": "output", "ref": coin, "label": "tgc:KYC:Kraken"}
            )

        def addresses() -> set[str]:
            wallet = store.load_wallet()
            return {
                o.address
                for tx in wallet.transactions
                for o in tx.outputs
                if o.own and o.address
            }

        used: set[str] = set()
        for n in range(args.count):
            # Wasabi: two fresh deposits of one segwit and one taproot coin.
            coins = [
                u
                for u in wasabi.unspent()
                if f"{u['txid']}:{u['index']}" not in used and u["amount"] == DEPOSIT
            ]
            segwit = next(u for u in coins if u["address"].startswith("bcrt1q"))
            taproot = next(u for u in coins if u["address"].startswith("bcrt1p"))
            pair = [
                (segwit["txid"], segwit["index"]),
                (taproot["txid"], taproot["index"]),
            ]
            used.update(f"{t}:{i}" for t, i in pair)
            destination = core.miner.call("getnewaddress", "", "bech32")
            height = core.height()
            txid = wasabi.send(destination, AMOUNT, pair, fee_rate=FEERATE)
            core.mine(1)
            sync(store)
            row = describe(core, txid, addresses(), height)
            rows.append({"builder": "wasabi", **row})

            # TheGreyCow: the selector's best pair among the unused coins.
            wallet = store.load().wallet
            exclude = used | {
                c for c in wallet.unspent() if not wallet.outputs()[c][1].address
            }
            destination = core.miner.call("getnewaddress", "", "bech32")
            request = SpendRequest(
                amount=AMOUNT,
                feerate=FEERATE,
                destination=destination,
                change_types=tuple(descriptor_type(d) for d in config.descriptors),
            )
            best = select_coins(wallet, STANDARD, request, exclude=exclude).proposals[0]
            used.update(best.coins)
            height = core.height()
            source = ChainSource(store, config)
            built = build(source, best.coins, destination, AMOUNT, best.fees)
            psbt = built.psbt
            for signer in wasabi.signers():
                signer.sign(psbt)
            assert wasabi.signers()[0].finalize_psbt(psbt)
            txid = core.node.call(
                "sendrawtransaction", psbt.extract_tx().serialize().hex()
            )
            core.mine(1)
            sync(store)
            row = describe(core, txid, addresses(), height)
            rows.append({"builder": "tgc", **row})
            print(f"{n + 1}/{args.count}", flush=True)

    summary: dict[str, Any] = {}
    for builder in ("wasabi", "tgc"):
        mine = [r for r in rows if r["builder"] == builder]
        summary[builder] = {
            key: dict(Counter(json.dumps(r[key]) for r in mine))
            for key in (
                "version",
                "locktime_vs_height",
                "sequences",
                "outputs",
                "payment_index",
                "change_larger",
                "bip69_inputs",
                "bip69_outputs",
                "change_type",
                "feerate",
            )
        }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps({"rows": rows, "summary": summary}, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
