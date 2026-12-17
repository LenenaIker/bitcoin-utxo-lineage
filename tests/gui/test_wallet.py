"""The app over a real data directory."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import bdkpython as bdk
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QFileDialog, QWidget
from pytestqt.qtbot import QtBot

from thegreycow import datadir
from thegreycow.cbf import ChainError, Progress, ProgressFn
from thegreycow.cli import EXIT_ERROR, main
from thegreycow.core.model.detect import ChainInput, ChainOutput, ChainTx
from thegreycow.core.model.domain import FounderClass
from thegreycow.core.privacy.suggest import Suggestion
from thegreycow.datadir import CandidateRow
from thegreycow.gui import privacy
from thegreycow.gui.common import short_ids
from thegreycow.gui.dialogs import (
    CandidatesDialog,
    InitDialog,
    LabelDialog,
    by_tag,
    reason_text,
    usual_coordinator,
)
from thegreycow.gui.real import RealWallet
from thegreycow.gui.session import origin_text
from thegreycow.gui.wallet import WalletWindow
from thegreycow.net import Route
from thegreycow.store import CoinjoinStatus, Store
from thegreycow.sync import (
    ChainConfig,
    ChainSource,
    DescriptorError,
    SourceKind,
    SyncReport,
)
from thegreycow.sync import apply_chain as apply

CHAIN = [
    ChainTx("aa", (ChainInput("x", 0),), (ChainOutput(0, 300_000, True),), 10),
    ChainTx(
        "bb",
        (ChainInput("y", 0),),
        (ChainOutput(0, 9, False), ChainOutput(1, 200_000, True)),
        11,
    ),
]
NEW = ChainTx("cc", (ChainInput("z", 0),), (ChainOutput(0, 50_000, True),), 21)
TO = "bcrt1q" + "q" * 38


def descriptors() -> tuple[str, str]:
    secret = bdk.DescriptorSecretKey(
        bdk.NetworkKind.TEST, bdk.Mnemonic(bdk.WordCount.WORDS12), None
    )
    desc = bdk.Descriptor.new_bip84(
        secret, bdk.KeychainKind.EXTERNAL, bdk.NetworkKind.TEST
    )
    public = str(desc).split("#")[0].replace("/0/*", "/<0;1>/*")
    return public, desc.to_string_with_secret()


PASSWORD = "contraseña de prueba"
"""Not empty, so a call that forgets the password fails."""


def config(descriptor: str) -> ChainConfig:
    return ChainConfig((descriptor,), "regtest", "tcp://127.0.0.1:1")


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Two deposits, as a sync leaves them. The BDK databases are empty, so
    the chain they would give is patched in."""
    path = tmp_path / "data"
    datadir.create(path, config(descriptors()[0]), PASSWORD)
    with Store.open_dir(path, PASSWORD) as store:
        apply(store, CHAIN, 20)
    monkeypatch.setattr(ChainSource, "chain_txs", lambda self: list(CHAIN))
    return path


def window(qtbot: QtBot, path: Path, **kw: object) -> WalletWindow:
    win = WalletWindow(RealWallet(path, "es", PASSWORD), **kw)  # type: ignore[arg-type]
    qtbot.addWidget(win)
    win.confirm = lambda text: True  # type: ignore[method-assign]
    return win


def groups(win: WalletWindow) -> dict[str, str]:
    return {row.coin: row.group for row in win.model.rows}


def test_the_window_shows_the_stored_coins(qtbot: QtBot, data_dir: Path) -> None:
    win = window(qtbot, data_dir)
    assert groups(win) == {"aa:0": "", "bb:1": ""}
    assert "Depósitos sin etiquetar: 2." in win.hint.text()
    # Nothing of the demo's editor, not even hidden.
    assert "edit_deposit" not in win.actions_
    assert not hasattr(win, "picker")


def test_label_writes_only_after_confirming(qtbot: QtBot, data_dir: Path) -> None:
    win = window(qtbot, data_dir)
    win.confirm = lambda text: False  # type: ignore[method-assign]
    assert not win.label("aa:0", "KYC:Kraken")
    assert groups(win)["aa:0"] == ""
    win.confirm = lambda text: True  # type: ignore[method-assign]
    assert win.label("aa:0", "KYC:Kraken")
    assert groups(win)["aa:0"] == "identificado"
    assert win.wallet.unlabelled() == ["bb:1"]
    assert "Depósitos sin etiquetar: 1." in win.hint.text()
    with Store.open_dir(data_dir, PASSWORD) as store:
        labels = store.labels()
        assert labels is not None
        assert labels.find("output", "aa:0")["label"] == "tgc:KYC:Kraken"  # type: ignore[index]
    assert not win.label("aa:0", "NOPE")
    assert "No se puede" in win.notice.text()
    assert not win.label("zz:0", "KYC")


def test_label_dialog_puts_the_unlabelled_first(qtbot: QtBot) -> None:
    dialog = LabelDialog(["aa", "aa:0", "bb", "bb:1"], ["bb:1"], "aa:0", "es")
    qtbot.addWidget(dialog)
    assert dialog.refs.itemData(0) == "bb:1"
    assert dialog.ref() == "aa:0"
    dialog.cls.setCurrentIndex(dialog.cls.findData("P2P-trace"))
    dialog.provider.setText("Bisq")
    assert dialog.tag() == "P2P-trace:Bisq"


def test_sync_runs_in_a_thread_and_reloads(qtbot: QtBot, data_dir: Path) -> None:
    seen: list[Path] = []

    def syncer(wallet: RealWallet, progress: object = None) -> SyncReport:
        seen.append(wallet.path)
        with wallet.store() as store:
            return apply(store, [*CHAIN, NEW], 25)

    win = window(qtbot, data_dir, syncer=syncer)
    win.start_sync()
    assert win.syncing() and not win.actions_["act_sync"].isEnabled()
    qtbot.waitUntil(lambda: not win.syncing(), timeout=5000)
    assert seen == [data_dir]
    assert "cc:0" in groups(win)
    assert "25" in win.status.text()
    assert win.actions_["act_sync"].isEnabled()


def test_a_failed_sync_says_why(qtbot: QtBot, data_dir: Path) -> None:
    def syncer(wallet: RealWallet, progress: object = None) -> SyncReport:
        raise RuntimeError("Electrum unreachable")

    win = window(qtbot, data_dir, syncer=syncer)
    win.start_sync()
    qtbot.waitUntil(lambda: not win.syncing(), timeout=5000)
    assert "Electrum unreachable" in win.notice.text()
    assert set(groups(win)) == {"aa:0", "bb:1"}


def test_rejecting_a_candidate(qtbot: QtBot, data_dir: Path) -> None:
    with Store.open_dir(data_dir, PASSWORD) as store:
        store.add_candidates(["bb"])
    win = window(qtbot, data_dir)
    assert "Candidatas a coinjoin por confirmar o rechazar: 1" in win.hint.text()
    (row,) = win.wallet.candidates()
    assert row.txid == "bb" and row.status is CoinjoinStatus.PENDING
    assert win.set_candidate("bb", False, "")
    with Store.open_dir(data_dir, PASSWORD) as store:
        assert store.candidates()["bb"].status is CoinjoinStatus.REJECTED
    assert "candidatas" not in win.hint.text()
    assert set(groups(win)) == {"aa:0", "bb:1"}
    assert not win.set_candidate("aa", True, "")


def test_note_of_a_pending_candidate(qtbot: QtBot, data_dir: Path) -> None:
    """Bench and selector say which coins descend from a pending candidate,
    as tgc eval and tgc send do, until it is confirmed or rejected."""
    with Store.open_dir(data_dir, PASSWORD) as store:
        store.add_candidates(["bb"])
    win = window(qtbot, data_dir)
    assert win.label("aa", "KYC:Kraken") and win.label("bb", "KYC:Kraken")
    win.select_coins(["bb:1"])
    win._refresh_bench()
    note = "Nota: bb tiene forma de coinjoin y está sin confirmar. De ella "
    note += "descienden: bb:1."
    assert note in win.bench_view.toPlainText()
    win.select_coins(["aa:0"])
    win._refresh_bench()
    assert "Nota:" not in win.bench_view.toPlainText()
    win.amount.setValue(250_000)
    win._run_selector()
    assert win.selection is not None and win.selection.proposals
    assert note in win.choices.text()
    assert win.set_candidate("bb", False, "")
    win._run_selector()
    assert "Nota:" not in win.choices.text()


def test_the_coordinator_comes_filled_in(qtbot: QtBot) -> None:
    def row(txid: str, status: CoinjoinStatus, coordinator: str | None) -> CandidateRow:
        return CandidateRow(txid, status, coordinator, 1, 4, {5_000: 5})

    pending = row("p", CoinjoinStatus.PENDING, None)
    assert usual_coordinator([pending]) == ""
    rows = [
        row("a", CoinjoinStatus.CONFIRMED, "kruw"),
        row("b", CoinjoinStatus.REJECTED, "otro"),
        row("c", CoinjoinStatus.CONFIRMED, "opencoordinator"),
        row("d", CoinjoinStatus.CONFIRMED, "kruw"),
        pending,
    ]
    assert usual_coordinator(rows) == "kruw"
    assert usual_coordinator(rows[:3]) == "opencoordinator"
    dialog = CandidatesDialog(rows, "es")
    qtbot.addWidget(dialog)
    assert dialog.coordinator.text() == "kruw"
    dialog = CandidatesDialog(rows, "es", coordinator="zksnacks")
    qtbot.addWidget(dialog)
    assert dialog.coordinator.text() == "zksnacks"


def test_import_and_export_labels(qtbot: QtBot, data_dir: Path, tmp_path: Path) -> None:
    win = window(qtbot, data_dir)
    source = tmp_path / "in.jsonl"
    source.write_text(
        json.dumps({"type": "output", "ref": "bb:1", "label": "sueldo tgc:F2F-anon"})
        + "\n",
        encoding="utf-8",
    )
    assert win.import_labels(source)
    assert groups(win)["bb:1"] == "sin rastro"
    out = tmp_path / "out.jsonl"
    assert win.export_labels(out, with_summary=False)
    records = [json.loads(line) for line in out.read_text().splitlines()]
    assert {"type": "output", "ref": "bb:1", "label": "sueldo tgc:F2F-anon"} in records
    assert not win.export_labels(out, with_summary=False)
    assert "existe" in win.notice.text()


def test_psbt_of_the_chosen_option(
    qtbot: QtBot, data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[object, ...]] = []

    def fake_build(
        source: object, coins: object, to: object, amount: object, fees: object
    ) -> object:
        calls.append((tuple(coins), to, amount))  # type: ignore[arg-type]
        psbt = SimpleNamespace(serialize=lambda: "cHNidP8=")
        return SimpleNamespace(psbt=psbt, txid="ab" * 32)

    monkeypatch.setattr(datadir, "build", fake_build)
    win = window(qtbot, data_dir)
    for ref in ("aa:0", "bb:1"):
        assert win.label(ref, "F2F-anon")
    win.amount.setValue(100_000)
    path = tmp_path / "pago.psbt"
    assert not win.write_psbt(path)
    assert "destino" in win.notice.text()
    win.destination.setText(TO)
    win._run_selector()
    assert win.selection is not None and win.selection.proposals
    # The last option with one coin, so that it is not the default (the
    # first) and a later amount can leave it out.
    singles = [i for i, p in enumerate(win.selection.proposals) if len(p.coins) == 1]
    last = singles[-1]
    assert last > 0
    win._option_picked(win.selection.proposals[last].coins)
    assert win.chosen_option == last
    win.confirm = lambda text: False  # type: ignore[method-assign]
    assert not win.write_psbt(path) and not path.exists()
    win.confirm = lambda text: True  # type: ignore[method-assign]
    assert win.write_psbt(path)
    assert path.read_text() == "cHNidP8=\n"
    ((coins, to, amount),) = calls
    assert coins == tuple(win.selection.proposals[last].coins)
    assert to == TO and amount == 100_000
    assert not win.write_psbt(path)
    assert "existe" in win.notice.text()
    # Fields changed so that the chosen option no longer comes up: only both
    # coins together cover 450,000 sats.
    assert coins != ("aa:0", "bb:1")
    win.amount.setValue(450_000)
    assert not win.write_psbt(tmp_path / "otra.psbt")
    assert "vuelve a elegir" in win.notice.text()


def test_psbt_of_the_maximum(
    qtbot: QtBot, data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As tgc send --max: the most without a serious warning, no change."""
    calls: list[tuple[object, ...]] = []

    def fake_build(
        source: object, coins: object, to: object, amount: object, fees: object
    ) -> object:
        calls.append((tuple(coins), to, amount, fees))  # type: ignore[arg-type]
        psbt = SimpleNamespace(serialize=lambda: "cHNidP8=")
        return SimpleNamespace(psbt=psbt, txid="cd" * 32)

    monkeypatch.setattr(datadir, "build", fake_build)
    win = window(qtbot, data_dir)
    path = tmp_path / "maximo.psbt"
    win.destination.setText(TO)
    assert not win.write_max_psbt(path)
    assert "aviso grave" in win.notice.text()
    for ref in ("aa:0", "bb:1"):
        assert win.label(ref, "F2F-anon")
    win.destination.setText("")
    assert not win.write_max_psbt(path)
    assert "destino" in win.notice.text()
    win.destination.setText(TO)
    expected = win.session.max_spend("standard", win.feerate.value(), TO).no_serious
    assert expected is not None
    win.confirm = lambda text: False  # type: ignore[method-assign]
    assert not win.write_max_psbt(path) and not path.exists()
    assert set(win.selected_coins()) == set(expected.coins)
    questions: list[str] = []

    def confirm(text: str) -> bool:
        questions.append(text)
        return True

    win.confirm = confirm  # type: ignore[method-assign]
    assert win.write_max_psbt(path)
    assert path.read_text() == "cHNidP8=\n"
    ((coins, to, amount, fees),) = calls
    assert coins == tuple(expected.coins) and to == TO
    assert amount == expected.amount
    assert fees == expected.fees
    assert "sin cambio" in questions[0]
    assert "PSBT del máximo escrita" in win.status.text()
    assert not win.write_max_psbt(path)
    assert "existe" in win.notice.text()


def test_creating_a_directory_refuses_private_keys(tmp_path: Path) -> None:
    public, private = descriptors()
    with pytest.raises(DescriptorError):
        RealWallet.create(tmp_path / "a", config(private))
    assert not datadir.initialized(tmp_path / "a")
    wallet = RealWallet.create(tmp_path / "b", config(public))
    assert datadir.initialized(wallet.path)
    with pytest.raises(datadir.DataDirError):
        RealWallet.create(tmp_path / "b", config(public))


def test_init_dialog_reads_one_descriptor_per_line(
    qtbot: QtBot, tmp_path: Path
) -> None:
    dialog = InitDialog(tmp_path, "es")
    qtbot.addWidget(dialog)
    dialog.descriptors.setPlainText("wpkh(a/<0;1>/*)\n\n tr(b/<0;1>/*) \n")
    dialog.network.setCurrentIndex(dialog.network.findData("regtest"))
    got = dialog.config()
    assert got.descriptors == ("wpkh(a/<0;1>/*)", "tr(b/<0;1>/*)")
    assert got.network == "regtest" and got.stop_gap == 200


def test_init_dialog_from_fingerprint_and_xpubs(qtbot: QtBot, tmp_path: Path) -> None:
    """A Wasabi wallet: the fields of its Wallet Info, the paths of the
    preset and the descriptors shown before anything is created."""
    secret = bdk.DescriptorSecretKey(
        bdk.NetworkKind.TEST, bdk.Mnemonic(bdk.WordCount.WORDS12), None
    )
    keys = {}
    for kind, path in (("segwit", "84h/0h/0h"), ("taproot", "86h/0h/0h")):
        public = str(secret.derive(bdk.DerivationPath(f"m/{path}")).as_public())
        fingerprint = public[1:9]
        keys[kind] = public.split("]")[1].split("/")[0]
    dialog = InitDialog(tmp_path, "es")
    qtbot.addWidget(dialog)
    dialog.tabs.setCurrentIndex(1)
    dialog.network.setCurrentIndex(dialog.network.findData("regtest"))
    assert dialog.paths["segwit"].text() == "84h/1h/0h"  # standard preset
    dialog.wallet.setCurrentIndex(dialog.wallet.findData("wasabi"))
    assert dialog.paths["segwit"].text() == "84h/0h/0h"
    assert dialog.paths["taproot"].text() == "86h/0h/0h"
    assert dialog.preview.toPlainText() == ""
    dialog.fingerprint.setText(fingerprint)
    assert "8 caracteres hexadecimales" not in dialog.preview.toPlainText()
    assert "al menos una" in dialog.preview.toPlainText()
    dialog.xpubs["segwit"].setText(keys["segwit"])
    dialog.xpubs["taproot"].setText(keys["taproot"])
    shown = dialog.preview.toPlainText().splitlines()
    assert shown[0].startswith(f"wpkh([{fingerprint}/84'/0'/0']")
    got = dialog.config()
    assert got.descriptors == tuple(shown) and got.network == "regtest"
    assert f"[{fingerprint}/86'/0'/0']{keys['taproot']}/<0;1>/*)" in shown[1]
    wallet = RealWallet.create(tmp_path / "w", got)
    assert datadir.initialized(wallet.path)

    dialog.network.setCurrentIndex(dialog.network.findData("testnet"))
    assert dialog.paths["segwit"].text() == ""
    assert "Wasabi no tiene cuentas en testnet" in dialog.preview.toPlainText()
    with pytest.raises(DescriptorError):
        dialog.config()


def test_gui_command_needs_a_directory(tmp_path: Path) -> None:
    path = tmp_path / "file.yaml"
    path.write_text("x", encoding="utf-8")
    assert main(["gui", str(path)]) == EXIT_ERROR


def test_label_dialog_offers_the_suggestions(qtbot: QtBot, data_dir: Path) -> None:
    """Step 9: the chosen coin's suggestions fill in the fields; the window
    still asks before writing."""
    with Store.open_dir(data_dir, PASSWORD) as store:
        store.upsert_label({"type": "tx", "ref": "bb", "label": "venta Bisq"})
    win = window(qtbot, data_dir)
    dialog = LabelDialog(
        win.wallet.deposits(),
        win.wallet.unlabelled(),
        "bb:1",
        "es",
        suggestions=win.wallet.suggestions_for,
    )
    qtbot.addWidget(dialog)
    assert [sg.tag for sg in dialog.found] == ["P2P-trace:Bisq"]
    assert dialog.use_buttons[0].text() == "Usar P2P-trace:Bisq"
    dialog.use_buttons[0].click()
    assert dialog.tag() == "P2P-trace:Bisq" and dialog.ref() == "bb:1"
    dialog.refs.setCurrentIndex(dialog.refs.findData("aa:0"))
    assert dialog.found == [] and dialog.use_buttons == []
    questions: list[str] = []

    def confirm(text: str) -> bool:
        questions.append(text)
        return True

    win.confirm = confirm  # type: ignore[method-assign]
    assert win.label("bb:1", "P2P-trace:Bisq")
    assert questions and groups(win)["bb:1"] == "rastro financiero"


def test_export_dialog_leaves_the_summary_out_by_default(qtbot: QtBot) -> None:
    """The summary reveals the genome to whoever gets the file: the app
    only adds it when asked."""
    from thegreycow.gui.dialogs import ExportDialog

    dialog = ExportDialog("es")
    qtbot.addWidget(dialog)
    assert not dialog.with_summary()
    dialog.summary.setChecked(True)
    assert dialog.with_summary()


def test_import_before_the_sync_says_the_labels_wait(
    qtbot: QtBot, tmp_path: Path
) -> None:
    path = tmp_path / "nuevo"
    datadir.create(path, config(descriptors()[0]), PASSWORD)
    win = window(qtbot, path)
    source = tmp_path / "in.jsonl"
    source.write_text(
        json.dumps({"type": "tx", "ref": "aa", "label": "tgc:KYC"}) + "\n",
        encoding="utf-8",
    )
    assert win.import_labels(source)
    text = win.status.text()
    assert "aún no están en la cartera: 1. Quedan guardadas" in text
    assert "Avisos" not in text


TXID = "913090cbfe4048933aa70841b669665fd2625d05d7a3611d3765ef2eb7de7182"


def test_one_button_per_tag_with_all_its_reasons() -> None:
    """Two reasons for KYC:Kraken gave two equal buttons."""
    h1 = Suggestion(
        f"{TXID}:1", FounderClass.KYC, "Kraken", "H1", f"{TXID}:0", "full ids"
    )
    h2 = Suggestion(
        f"{TXID}:1", FounderClass.KYC, "Kraken", "H2", "retirada Kraken", "x"
    )
    bisq = Suggestion(f"{TXID}:1", FounderClass.P2P_TRACE, "Bisq", "H2", "Bisq", "x")
    assert by_tag([h1, bisq, h2]) == [[h1, h2], [bisq]]
    assert reason_text(h1, "es") == (
        "913090cb…:1 viene de la misma transacción que 913090cb…:0, que "
        "etiquetaste como KYC:Kraken."
    )
    assert reason_text(h2, "es").startswith('La etiqueta "retirada Kraken" nombra')


def test_label_dialog_merges_the_buttons_and_shortens_ids(
    qtbot: QtBot, data_dir: Path
) -> None:
    with Store.open_dir(data_dir, PASSWORD) as store:
        store.upsert_label({"type": "tx", "ref": "bb", "label": "venta Bisq"})
    dialog = LabelDialog(
        [f"{TXID}:1", "bb:1"],
        [f"{TXID}:1"],
        f"{TXID}:1",
        "es",
        suggestions=lambda ref: [
            Suggestion(ref, FounderClass.KYC, "Kraken", "H1", f"{TXID}:0", "a"),
            Suggestion(ref, FounderClass.KYC, "Kraken", "H2", "retirada Kraken", "b"),
        ],
    )
    qtbot.addWidget(dialog)
    assert [b.text() for b in dialog.use_buttons] == ["Usar KYC:Kraken"]
    assert dialog.refs.itemText(0) == "913090cb…:1 (sin etiquetar)"
    assert dialog.ref() == f"{TXID}:1"


def test_short_ids_in_sentences() -> None:
    assert short_ids(f"Monedas: {TXID}:0, {TXID}:1.") == (
        "Monedas: 913090cb…:0, 913090cb…:1."
    )
    assert short_ids("aa:0 y bb:1") == "aa:0 y bb:1"


def test_the_list_shows_the_origin_on_its_group_colour(
    qtbot: QtBot, data_dir: Path
) -> None:
    win = window(qtbot, data_dir)
    assert win.label("aa:0", "KYC:Kraken")
    column = win.model.headers.index("Origen")
    row = [r.coin for r in win.model.rows].index("aa:0")
    index = win.model.index(row, column)
    assert win.model.data(index) == "KYC:Kraken"
    tip = str(win.model.data(index, Qt.ItemDataRole.ToolTipRole))
    assert tip.startswith("KYC:Kraken\n") and "identificado" in tip
    unlabelled = win.model.index(1 - row, column)
    assert win.model.data(unlabelled) == "sin etiquetar"


def test_a_long_origin_does_not_widen_the_list(qtbot: QtBot, data_dir: Path) -> None:
    from thegreycow.gui.window import GROUP_COLUMN, ORIGIN_WIDTH

    win = window(qtbot, data_dir)
    assert win.label("aa:0", "F2F-anon:" + "UnNombreMuyLargoDeVerdad" * 2)
    win.reload()
    assert win.table.columnWidth(GROUP_COLUMN) == ORIGIN_WIDTH


def test_origin_text_counts_what_does_not_fit() -> None:
    from thegreycow.core.model.domain import Founder, Wallet

    founders = {
        "a": Founder("a", FounderClass.KYC, "Kraken"),
        "b": Founder("b", FounderClass.F2F_ANON),
        "c": Founder("c", FounderClass.KYC, "Kraken"),
        "d": Founder("d", FounderClass.P2P_TRACE, "Bisq"),
    }
    w = Wallet(founders=founders, transactions=())
    assert origin_text(w, frozenset({"a", "c"})) == "KYC:Kraken"
    assert origin_text(w, frozenset(founders)) == "F2F-anon + KYC:Kraken +1"


def test_the_strip_says_nothing_while_nothing_can_be_sent(
    qtbot: QtBot, data_dir: Path
) -> None:
    """Deposits still unlabelled: no figure of one transaction, and those
    buttons cannot be clicked."""
    win = window(qtbot, data_dir)
    assert win.strip.cell("max_no_block").amount is None
    button = win.strip.buttons[2]
    assert button.text() == "Sin bloqueo: nada"
    assert not button.isEnabled()


def test_import_without_classes_points_to_the_suggestions(
    qtbot: QtBot, data_dir: Path, tmp_path: Path
) -> None:
    win = window(qtbot, data_dir)
    source = tmp_path / "sparrow.jsonl"
    source.write_text(
        json.dumps({"type": "tx", "ref": "bb", "label": "compra Bisq"}) + "\n",
        encoding="utf-8",
    )
    assert win.import_labels(source)
    text = win.status.text()
    assert "Ninguna etiqueta asigna un origen nuevo." in text
    assert "hay sugerencias para 1 monedas en Etiquetar depósito" in text


def test_init_dialog_takes_sparrow_export_and_checks_the_network(
    qtbot: QtBot, tmp_path: Path
) -> None:
    public, _ = descriptors()
    receive = public.replace("/<0;1>/*", "/0/*")
    dialog = InitDialog(tmp_path, "es")
    qtbot.addWidget(dialog)
    dialog.descriptors.setPlainText(
        f"# Receive and change descriptor:\n{public}\n\n# Receive descriptor:\n"
        f"{receive}\n"
    )
    refused = dialog.d_preview.toPlainText()
    assert refused.startswith("El descriptor tiene claves de una red de prueba (tpub)")
    dialog.network.setCurrentIndex(dialog.network.findData("regtest"))
    shown = dialog.d_preview.toPlainText().splitlines()
    assert shown[0].startswith("wpkh(") and "/<0;1>/*" in shown[0]
    assert shown[1].startswith("Se dejan fuera 1 descriptores")
    assert dialog.config().descriptors == (public,)


def test_init_dialog_reads_filters_by_default(qtbot: QtBot, tmp_path: Path) -> None:
    """Plan v1.0, step 5: compact block filters are the default source. The
    birthday only counts on mainnet, where bdk-ffi can start later."""
    dialog = InitDialog(tmp_path, "es")
    qtbot.addWidget(dialog)
    dialog.descriptors.setPlainText("wpkh(a/<0;1>/*)")
    assert dialog.filters() and not dialog.electrum.isEnabled()
    assert dialog.birthday.isEnabled()  # bitcoin is the default network
    dialog.peers.setText("192.168.1.10:8333, 10.0.0.2")
    dialog.birthday.setValue(850_123)
    got = dialog.config()
    assert got.source is SourceKind.CBF
    assert got.peers == ("192.168.1.10:8333", "10.0.0.2")
    assert got.birthday == 850_123 and got.electrum is None
    dialog.network.setCurrentIndex(dialog.network.findData("regtest"))
    assert not dialog.birthday.isEnabled()
    assert dialog.config().birthday is None
    dialog.source.setCurrentIndex(dialog.source.findData("electrum"))
    assert dialog.electrum.isEnabled() and not dialog.peers.isEnabled()
    got = dialog.config()
    assert got.source is SourceKind.ELECTRUM and got.peers == ()
    assert "ve todas tus direcciones" in dialog.source_note.text()
    dialog.electrum.setText("ssl://e.example.com:50002")
    dialog.clearnet.setChecked(True)
    dialog.proxy.setText("127.0.0.1:9050")
    got = dialog.config()
    assert got.clearnet and got.proxy == "127.0.0.1:9050"
    dialog.proxy.setText("tor")
    with pytest.raises(ChainError, match="invalid proxy"):
        dialog.config()
    dialog.proxy.clear()
    assert dialog.config().proxy == "auto"
    dialog.electrum.setText("  ")
    with pytest.raises(ChainError, match="Electrum server address is missing"):
        dialog.config()
    dialog.source.setCurrentIndex(dialog.source.findData("cbf"))
    assert not dialog.clearnet.isEnabled()
    assert not dialog.config().clearnet


def test_a_filters_wallet_says_unconfirmed_is_not_seen(
    qtbot: QtBot, tmp_path: Path
) -> None:
    path = tmp_path / "filters"
    config = ChainConfig((descriptors()[0],), "regtest", peers=("127.0.0.1",))
    datadir.create(path, config, PASSWORD)
    win = window(qtbot, path)
    assert "todavía no se ve" in win.hint.text()


def test_sync_progress_shows_in_the_status_bar(qtbot: QtBot, data_dir: Path) -> None:
    win = window(qtbot, data_dir)
    assert "todavía no se ve" not in win.hint.text()  # Electrum
    win._sync_progress(Progress(0, 2, 812_345, 42.0))
    assert "Descriptor 1 de 2: filtros al 42 %" in win.sync_state.text()
    assert "812345" in win.sync_state.text()


def test_the_sync_thread_passes_progress_on(qtbot: QtBot, data_dir: Path) -> None:
    got: list[object] = []

    def syncer(wallet: RealWallet, progress: ProgressFn | None = None) -> SyncReport:
        assert progress is not None
        progress(Progress(0, 1, 7, 50.0))
        with wallet.store() as store:
            return apply(store, CHAIN, 25)

    win = window(qtbot, data_dir, syncer=syncer)
    win._sync_progress = got.append  # type: ignore[method-assign,assignment]
    win.start_sync()
    qtbot.waitUntil(lambda: not win.syncing(), timeout=5000)
    assert got == [Progress(0, 1, 7, 50.0)]


def test_a_sync_without_tor_says_so(qtbot: QtBot, data_dir: Path) -> None:
    """Plan v1.0, step 6: the warning stays in the hint line."""

    def syncer(wallet: RealWallet, progress: object = None) -> SyncReport:
        with wallet.store() as store:
            report = apply(store, CHAIN, 25)
        return replace(report, route=Route.CLEARNET)

    win = window(qtbot, data_dir, syncer=syncer)
    assert "sin Tor" not in win.hint.text()
    win.start_sync()
    qtbot.waitUntil(lambda: not win.syncing(), timeout=5000)
    assert "Electrum sin Tor, con tu permiso" in win.hint.text()


def test_file_dialogs_leave_nothing_behind(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The desktop's dialog would list the file in its recent files, and
    Qt's would keep the last folder in ~/.config/QtProject.conf."""
    folder = privacy.keep_qt_settings_private()
    settings = QSettings(QSettings.Scope.UserScope, "QtProject")
    assert settings.fileName().startswith(folder)
    seen: list[object] = []

    def fake(*args: object) -> tuple[str, str]:
        seen.append(args[-1])
        return "", ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", fake)
    parent = QWidget()
    qtbot.addWidget(parent)
    assert privacy.save_file(parent, "t", "PSBT (*.psbt)") == ""
    assert privacy.open_file(parent, "t", "BIP-329 (*.jsonl)") == ""
    assert seen == [QFileDialog.Option.DontUseNativeDialog] * 2
