"""Regtest validation scenario.

Five Wasabi wallets on the three daemons coinjoin for several rounds.
TheGreyCow observes one of them (``observed``) through its public
descriptors, as it would a real wallet:

1. Deposits from distinct origins: KYC, P2P with a bank trail, cash. The
   peers get deposits of similar amounts so the denominations overlap.
2. Rounds until ``rounds`` coinjoins are mined; Wasabi remixes on its own.
3. From the observed wallet, through Wasabi: a payment, a consolidation and
   a mixed coin sent to itself, with its score in the mempool and once
   confirmed (does the second pass halve it?).
4. TheGreyCow: init, sync, labels from the known origins, every candidate
   confirmed (they are real rounds).
5. The selector for several payments; one PSBT is signed by the test signer
   and broadcast.
6. ``compare.py`` on every coin, and the ground truth of every round.
7. The observed wallet restored from its mnemonic on another daemon, and
   its scores next to the live wallet's and the core's one-pass reference
   (what does a restored wallet show?).

Run it with the stack up::

    uv run python regtest/scenarios.py --rounds 4 --out regtest/results
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from compare import as_json, compare_coins, ownership, round_stats
from harness import ELECTRUM_URL, BitcoinCore, WasabiWallet, wait_until

from thegreycow.core.model.domain import Wallet
from thegreycow.core.model.genome import genome
from thegreycow.core.privacy.anonset import intersect
from thegreycow.core.privacy.params import STANDARD, STRICT
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select import SpendRequest, select_coins
from thegreycow.core.select.fees import descriptor_type
from thegreycow.psbt import build
from thegreycow.store import CoinjoinStatus, Store
from thegreycow.sync import ChainConfig, ChainSource, save_config, sync

OBSERVED_DEPOSITS = [
    (12_000_000, "KYC:Kraken"),
    (8_000_000, "KYC:Kraken"),
    (10_000_000, "P2P-trace:Bisq"),
    (5_000_000, "F2F-anon"),
]
PEER_DEPOSITS = [10_000_000, 8_000_000, 5_000_000]
PAYMENTS = [300_000, 2_500_000, 9_000_000]
RESTORE_DAEMON = "dave"
"""A daemon with no other wallet: wallets of one daemon share their
transaction store, so restoring next to a participant of the same rounds
mixes their analyses (WalletWasabi issue #7453)."""
TOLERANCE = 0.01


@dataclass
class Run:
    core: BitcoinCore
    observed: WasabiWallet
    peers: list[WasabiWallet]
    origins: dict[str, str] = field(default_factory=dict)
    """Deposit txid of the observed wallet -> TheGreyCow tag."""
    rounds: list[str] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    self_spend: dict[str, Any] = field(default_factory=dict)
    """The mixed coin sent to itself: input, output and their scores."""
    snapshots: dict[str, dict[str, float]] = field(default_factory=dict)
    """Wasabi's score of every observed coin at each stage. Wasabi lowers the
    score of a coin when it is spent, so a spent coin is compared with the
    score it had before."""

    def snapshot(self, stage: str) -> None:
        self.snapshots[stage] = {
            f"{c['txid']}:{c['index']}": float(c["anonymityScore"])
            for c in self.observed.coins()
        }

    @property
    def wallets(self) -> list[WasabiWallet]:
        return [self.observed, *self.peers]

    def say(self, text: str) -> None:
        line = f"{time.strftime('%H:%M:%S')} {text}"
        self.log.append(line)
        print(line, flush=True)


def setup(core: BitcoinCore) -> Run:
    core.fund_miner()
    observed = WasabiWallet.create("alice", "observed")
    peers = [
        WasabiWallet.create(daemon, f"peer-{daemon}")
        for daemon in ("bob", "carol", "bob", "carol")
    ]
    run = Run(core, observed, peers)
    for amount, tag in OBSERVED_DEPOSITS:
        txid = core.send(observed.new_address(), amount)
        run.origins[txid] = tag
    for peer in peers:
        for amount in PEER_DEPOSITS:
            core.send(peer.new_address(), amount)
    core.mine(1)
    for w in run.wallets:
        expected = len(OBSERVED_DEPOSITS) if w is observed else len(PEER_DEPOSITS)
        wait_until(lambda w=w, n=expected: len(w.unspent()) == n, 180, "deposits")  # type: ignore[misc]
    run.say(f"funded {len(run.wallets)} wallets")
    return run


def coinjoin(run: Run, rounds: int, timeout: float) -> None:
    """Let the wallets coinjoin, mining each round, until ``rounds`` rounds."""
    known = {(c["txid"], c["index"]) for w in run.wallets for c in w.coins()}
    for w in run.wallets:
        w.start_coinjoin()
    deadline = time.monotonic() + timeout
    try:
        while len(run.rounds) < rounds and time.monotonic() < deadline:
            time.sleep(5)
            for txid in run.core.node.call("getrawmempool"):
                if txid in run.rounds:
                    continue
                raw = run.core.raw_tx(txid)
                ours = [i for i in raw["vin"] if (i["txid"], i["vout"]) in known]
                if len(ours) >= 2 and len(raw["vin"]) >= 3:
                    run.rounds.append(txid)
                    run.say(
                        f"round {len(run.rounds)}: {txid[:12]} with "
                        f"{len(raw['vin'])} inputs, {len(raw['vout'])} outputs"
                    )
            if run.core.node.call("getrawmempool"):
                run.core.mine(1)
                time.sleep(8)
                run.snapshot(f"block_{run.core.height()}")
                known |= {
                    (c["txid"], c["index"]) for w in run.wallets for c in w.coins()
                }
    finally:
        for w in run.wallets:
            w.stop_coinjoin()
    run.core.mine(1)
    run.say(f"{len(run.rounds)} rounds mined")


def spend_with_wasabi(run: Run) -> None:
    """A payment and a consolidation from the observed wallet."""
    run.snapshot("after_rounds")
    coins = sorted(run.observed.unspent(), key=lambda c: -c["amount"])
    if len(coins) < 3:
        run.say("not enough coins for the Wasabi spends")
        return
    pay_to = run.core.miner.call("getnewaddress")
    first = coins[0]
    run.observed.send(pay_to, first["amount"] // 3, [(first["txid"], first["index"])])
    run.core.mine(1)
    run.say("Wasabi payment mined")
    time.sleep(5)
    run.snapshot("after_payment")
    coins = sorted(run.observed.unspent(), key=lambda c: c["amount"])
    # Prefer two sisters (same round, same amount): the case of R4.
    sisters = [
        [c for c in coins if (c["txid"], c["amount"]) == (a["txid"], a["amount"])]
        for a in coins
    ]
    pair = next((g[:2] for g in sisters if len(g) >= 2), coins[:2])
    kind = "sisters" if pair[0]["txid"] == pair[1]["txid"] else "two coins"
    run.say(f"consolidating {kind}")
    total = sum(c["amount"] for c in pair)
    own = run.observed.new_address(label="consolidation")
    run.observed.send(
        own, total, [(c["txid"], c["index"]) for c in pair], subtract_fee=True
    )
    run.core.mine(1)
    run.say("Wasabi consolidation mined")
    time.sleep(5)
    run.snapshot("after_consolidation")


def self_spend_with_wasabi(run: Run) -> None:
    """A mixed coin of the observed wallet sent to itself through Wasabi.

    Wasabi analyzes its own transactions when they enter the mempool and
    again when they confirm. The code predicts that the second pass halves a
    one-coin self-spend (``intersect`` of the first result with itself).
    """
    scores = {
        (c["txid"], c["index"]): float(c["anonymityScore"])
        for c in run.observed.coins()
    }
    mixed = [
        c
        for c in run.observed.unspent()
        if c["txid"] in run.rounds
        and _is_equal_output(run, c["txid"], c["amount"])
        and scores[(c["txid"], c["index"])] >= 2
    ]
    if not mixed:
        run.say("no mixed coin with a score of 2 or more for the self-spend")
        return
    coin = max(mixed, key=lambda c: scores[(c["txid"], c["index"])])
    before = scores[(coin["txid"], coin["index"])]
    own = run.observed.new_address(label="self-spend")
    txid = run.observed.send(
        own,
        int(coin["amount"]),
        [(coin["txid"], coin["index"])],
        subtract_fee=True,
    )
    wait_until(lambda: _score_of_output(run, txid) is not None, 120, "the self-spend")
    time.sleep(5)
    in_mempool = _score_of_output(run, txid)
    run.snapshot("self_spend_mempool")
    mined = time.monotonic()
    run.core.mine(1)
    try:
        wait_until(
            lambda: _score_of_output(run, txid) != in_mempool,
            300,
            "the second pass of the self-spend",
            every=5,
        )
    except TimeoutError as exc:
        run.say(str(exc))
    waited = time.monotonic() - mined
    confirmed = _score_of_output(run, txid)
    run.snapshot("self_spend_confirmed")
    run.self_spend = {
        "input": f"{coin['txid']}:{coin['index']}",
        "input_score": before,
        "txid": txid,
        "mempool_score": in_mempool,
        "confirmed_score": confirmed,
        "predicted_second_pass": intersect([before, before]),
        "seconds_to_second_pass": round(waited),
    }
    run.say(
        f"self-spend of a coin at {before:.3f}: {in_mempool} in the mempool, "
        f"{confirmed} once confirmed ({waited:.0f} s after the block)"
    )


def _is_equal_output(run: Run, txid: str, amount: int) -> bool:
    raw = run.core.raw_tx(txid)
    sats = [round(o["value"] * 100_000_000) for o in raw["vout"]]
    return sats.count(int(amount)) >= 2


def _score_of_output(run: Run, txid: str) -> float | None:
    for c in run.observed.coins():
        if c["txid"] == txid:
            return float(c["anonymityScore"])
    return None


def restore(run: Run, wallet: Wallet, timeout: float) -> dict[str, Any]:
    """Restore the observed wallet from its mnemonic on another daemon.

    A restored wallet meets each transaction once, in its block, so the
    expectation is the core's one-pass reference. Each row also has the
    live wallet's score (which went through both passes) for comparison.
    """
    if run.observed.mnemonic is None:
        raise RuntimeError("the observed wallet was not created by the harness")
    restored = WasabiWallet(RESTORE_DAEMON, f"restored-{run.observed.name}")
    restored.root.call("recoverwallet", restored.name, run.observed.mnemonic, "")
    restored.root.call("loadwallet", restored.name)
    wait_until(lambda: restored.info().get("loaded") is True, 120, "restored wallet")
    live = {f"{c['txid']}:{c['index']}": c for c in run.observed.coins()}

    def caught_up() -> bool:
        return set(live) <= {f"{c['txid']}:{c['index']}" for c in restored.coins()}

    try:
        wait_until(caught_up, timeout, "every restored coin", every=10)
    except TimeoutError as exc:
        run.say(str(exc))
    time.sleep(10)
    outputs = wallet.outputs()
    rows: list[dict[str, Any]] = []
    for c in restored.coins():
        coin = f"{c['txid']}:{c['index']}"
        reference = (
            genome(wallet, coin, STANDARD).wasabi_anonset if coin in outputs else None
        )
        rows.append(
            {
                "coin": coin,
                "spent": c.get("spentBy") is not None,
                "restored": float(c["anonymityScore"]),
                "live": float(live[coin]["anonymityScore"]) if coin in live else None,
                "reference": reference,
            }
        )
    unspent = [r for r in rows if not r["spent"] and r["reference"] is not None]
    result: dict[str, Any] = {
        "rows": rows,
        "missing": sorted(set(live) - {r["coin"] for r in rows}),
        "unspent": len(unspent),
        "unspent_equal_reference": sum(
            _close(r["restored"], r["reference"]) for r in unspent
        ),
        "unspent_equal_live": sum(
            r["live"] is not None and _close(r["restored"], r["live"]) for r in unspent
        ),
    }
    run.say(
        f"restored wallet: {result['unspent_equal_reference']} of {len(unspent)} "
        f"unspent coins match the one-pass reference, "
        f"{result['unspent_equal_live']} the live wallet; "
        f"{len(result['missing'])} coins not found"
    )
    return result


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE * b + 1e-9


def observe(run: Run, data: Path) -> Store:
    store = Store.open_dir(data)
    config = ChainConfig(tuple(run.observed.descriptors()), "regtest", ELECTRUM_URL)
    save_config(store, config)
    height = run.core.height()

    def caught_up() -> bool:
        return sync(store).tip_height >= height

    wait_until(caught_up, 120, "TheGreyCow sync")
    for txid, tag in run.origins.items():
        store.upsert_label({"type": "tx", "ref": txid, "label": f"tgc:{tag}"})
    for txid, cand in store.candidates().items():
        if cand.status is CoinjoinStatus.PENDING:
            store.set_candidate(txid, CoinjoinStatus.CONFIRMED, "regtest")
    sync(store)
    run.say(f"TheGreyCow confirmed {len(store.candidates())} candidates")
    return store


def select_and_send(run: Run, store: Store, data: Path) -> list[dict[str, Any]]:
    results = []
    wf = store.load()
    config = ChainConfig(tuple(run.observed.descriptors()), "regtest", ELECTRUM_URL)
    destination = run.core.miner.call("getnewaddress")
    sent = False
    for profile in (STANDARD, STRICT):
        for amount in PAYMENTS:
            request = SpendRequest(
                amount=amount,
                feerate=2,
                destination=destination,
                height=wf.wallet.tip_height,
                change_types=tuple(descriptor_type(d) for d in config.descriptors),
            )
            sel = select_coins(wf.wallet, profile, request)
            blocked = [p for p in sel.proposals if p.report.verdict is Verdict.BLOCK]
            results.append(
                {
                    "profile": profile.name,
                    "amount": amount,
                    "method": sel.method,
                    "excluded": {c: sorted(r) for c, r in sel.excluded.items()},
                    "proposals": [
                        {
                            "coins": list(p.coins),
                            "total": p.total,
                            "bits": p.report.bits,
                            "verdict": p.report.verdict.name,
                            "rules": sorted(p.report.rules),
                        }
                        for p in sel.proposals
                    ],
                    "blocked_proposals": len(blocked),
                }
            )
            if sel.proposals and not sent and profile is STANDARD:
                best = sel.proposals[0]
                source = ChainSource(store, config)
                built = build(source, best.coins, destination, amount, best.fees)
                for signer in run.observed.signers():
                    signer.sign(built.psbt)
                run.observed.signers()[0].finalize_psbt(built.psbt)
                raw = built.psbt.extract_tx().serialize().hex()
                run.core.node.call("sendrawtransaction", raw)
                run.core.mine(1)
                sent = True
                run.say(f"selector PSBT for {amount} sats broadcast: {built.txid[:12]}")
    sync(store)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=3600)
    parser.add_argument("--out", type=Path, default=Path("regtest/results"))
    parser.add_argument("--restore-timeout", type=float, default=900)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    core = BitcoinCore()
    run = setup(core)
    coinjoin(run, args.rounds, args.timeout)
    spend_with_wasabi(run)
    self_spend_with_wasabi(run)
    data = args.out / "observed"
    store = observe(run, data)
    selections = select_and_send(run, store, data)
    time.sleep(10)  # let Wasabi see the selector's spend
    run.snapshot("final")
    wallet = store.load().wallet
    report: dict[str, Any] = {}
    for profile in (STANDARD, STRICT):
        rows, missing = compare_coins(run.observed, wallet, profile, run.snapshots)
        stats = round_stats(core, run.rounds, ownership(run.wallets))
        report[profile.name] = {**as_json(rows, stats), "only_in_wasabi": missing}
    report["selections"] = selections
    report["self_spend"] = run.self_spend
    report["restored"] = restore(run, wallet, args.restore_timeout)
    report["log"] = run.log
    report["snapshots"] = run.snapshots
    report["wallets"] = {w.name: w.daemon for w in run.wallets}
    report["log"] = run.log
    store.close()
    path = args.out / "results.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    for name in ("standard", "strict"):
        print(name, json.dumps(report[name]["summary"]))
    print(f"results in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
