"""Step 10 of v0.3: the seven flows of the design through the app, on regtest.

Create the data directory from Wasabi's public descriptors and import
BIP-329 labels; sync in the window's thread; label a deposit; confirm a real
coinjoin round; see what to exclude before the next round; write the PSBT of
a combination, sign it outside the app and see it after a sync; export
BIP-329 with the genome summary.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import bdkpython as bdk
from chains import Chain
from harness import BitcoinCore, WasabiWallet, run_round, wait_until
from pytestqt.qtbot import QtBot

from thegreycow.gui.real import RealWallet
from thegreycow.gui.wallet import WalletWindow
from thegreycow.store import CoinjoinStatus

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def synced(qtbot: QtBot, win: WalletWindow) -> None:
    win.start_sync()
    qtbot.waitUntil(lambda: not win.syncing(), timeout=120_000)
    assert "No se pudo" not in win.status.text(), win.status.text()


def test_the_seven_flows(
    qtbot: QtBot, core: BitcoinCore, tmp_path: Path, chain: Chain
) -> None:
    wallets = [
        WasabiWallet.create(d, chain.name(f"gui-{d}"))
        for d in ("alice", "bob", "carol")
    ]
    alice = wallets[0]
    kyc = core.send(alice.new_address(), 10_000_000)
    cash = core.send(alice.new_address(), 400_000)
    for w in wallets[1:]:
        for _ in range(2):
            core.send(w.new_address(), 10_000_000)
    core.mine(1)
    for w in wallets:
        wait_until(lambda w=w: len(w.unspent()) >= 2, 120, "deposits")  # type: ignore[misc]

    # Flow 1: create from public descriptors, import BIP-329.
    config = chain.config(alice.descriptors())
    wallet = RealWallet.create(tmp_path / "alice", config, "es")
    win = WalletWindow(wallet)
    qtbot.addWidget(win)
    questions: list[str] = []

    def confirm(text: str) -> bool:
        questions.append(text)
        return True

    win.confirm = confirm  # type: ignore[method-assign]

    def coins() -> set[str]:
        return {row.coin for row in win.model.rows}

    def has_both() -> bool:
        synced(qtbot, win)
        return {f"{kyc}:", f"{cash}:"} <= {c[:65] for c in coins()}

    wait_until(has_both, 120, "the deposits in the app")
    (cash_coin,) = [c for c in coins() if c.startswith(cash)]
    labels = tmp_path / "in.jsonl"
    record = {"type": "tx", "ref": cash, "label": "venta tgc:F2F-anon"}
    labels.write_text(json.dumps(record) + "\n", encoding="utf-8")
    assert win.import_labels(labels)

    # Flow 2: label a deposit (without suggestions until step 9).
    assert win.label(kyc, "KYC:Kraken")
    assert win.wallet.unlabelled() == []

    # Flow 4 (before the round): the exclusions for the next round.
    panel = win.exclusion_panel
    assert panel.calls(), "the round goes to one group, the other is excluded"

    # Flow 3: a real round, detected and confirmed.
    for c in alice.unspent():
        if c["txid"] == cash:
            alice.exclude(c["txid"], c["index"])
    txid = run_round(core, wallets)

    def candidate() -> bool:
        synced(qtbot, win)
        return any(r.txid == txid for r in win.wallet.candidates())

    wait_until(candidate, 120, "the round as a candidate")
    assert win.set_candidate(txid, True, "regtest")
    rows = {r.txid: r for r in win.wallet.candidates()}
    assert rows[txid].status is CoinjoinStatus.CONFIRMED
    assert any(c.startswith(txid) for c in coins())

    # Flow 5: the PSBT of a combination, signed and broadcast outside.
    destination = core.miner.call("getnewaddress")
    win.destination.setText(destination)
    win.amount.setValue(150_000)
    out = tmp_path / "pay.psbt"
    assert win.write_psbt(out)
    psbt = bdk.Psbt(out.read_text("ascii").strip())
    for signer in alice.signers():
        signer.sign(psbt)
    assert alice.signers()[0].finalize_psbt(psbt)
    paid = core.node.call("sendrawtransaction", psbt.extract_tx().serialize().hex())
    core.mine(1)

    # Flow 6: a sync shows the signed transaction.
    def seen() -> bool:
        synced(qtbot, win)
        return any(t.id == paid for t in win.session.wallet.transactions)

    wait_until(seen, 120, "the payment in the app")

    # Flow 7: BIP-329 export with the genome summary.
    exported = tmp_path / "out.jsonl"
    assert win.export_labels(exported, with_summary=True)
    records = [json.loads(line) for line in exported.read_text().splitlines()]
    assert any(r.get("ref") == cash_coin or r.get("ref") == cash for r in records)
    assert any("tgc:" in str(r.get("label", "")) for r in records)
    assert len(questions) == 4  # import, label, coinjoin, PSBT
