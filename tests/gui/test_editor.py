"""The assumptions editor of the demo."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from scenario_loader import SCENARIO_DIR

from thegreycow.cli import main
from thegreycow.core import FounderClass
from thegreycow.gui import session as edits
from thegreycow.gui.app import DemoWindow
from thegreycow.gui.editor import DepositDialog, RoundDialog
from thegreycow.gui.session import open_file
from thegreycow.wallet_file import load

Capture = pytest.CaptureFixture[str]


def window(qtbot: QtBot, path: Path) -> DemoWindow:
    win = DemoWindow([open_file(path)], "es")
    qtbot.addWidget(win)
    return win


def test_edit_export_and_eval_agree(
    qtbot: QtBot, tmp_path: Path, capsys: Capture
) -> None:
    source = tmp_path / "E01.yaml"
    shutil.copy(SCENARIO_DIR / "E01.yaml", source)
    before = source.read_bytes()
    win = window(qtbot, source)
    s = win.session
    assert win.apply(lambda: edits.deposit(s, 400_000, FounderClass.KYC, "Bitstamp"))
    kyc = win.selected_coins()
    assert win.apply(
        lambda: edits.coinjoin(win.session, kyc, 100_000, 3, 60, 50, fee=300)
    )
    mixed = win.selected_coins()[:3]
    assert win.apply(lambda: edits.payment(win.session, mixed[:1], 30_000, fee=150))
    win.select_coins(mixed[1:])
    out = tmp_path / "edited.yaml"
    assert win.export_to(out)
    assert source.read_bytes() == before  # the source is never written
    assert load(out).wallet == win.session.wallet
    capsys.readouterr()
    main(["eval", str(out), "--coins", ",".join(mixed[1:]), "--profile", "standard"])
    assert win.bench_view.toPlainText() == capsys.readouterr().out.rstrip("\n")
    assert "(editada)" in win.windowTitle()


def test_a_refused_edit_changes_nothing(qtbot: QtBot) -> None:
    win = window(qtbot, SCENARIO_DIR / "E03.yaml")
    wallet = win.session.wallet
    coin = win.model.rows[0].coin
    assert not win.apply(lambda: edits.payment(win.session, [coin], 10**12))
    assert "No se puede" in win.notice.text()
    assert win.session.wallet == wallet and not win.undo_stack


def test_undo_goes_back_step_by_step(qtbot: QtBot) -> None:
    win = window(qtbot, SCENARIO_DIR / "E03.yaml")
    original = win.session.wallet
    title = win.windowTitle()
    assert win.apply(lambda: edits.deposit(win.session, 1000, None, None))
    first = win.session.wallet
    assert win.apply(lambda: edits.deposit(win.session, 2000, None, None))
    win.undo()
    assert win.session.wallet == first
    win.undo()
    assert win.session.wallet == original
    assert win.windowTitle() == title
    win.undo()  # nothing left: no change
    assert win.session.wallet == original


def test_export_refuses_to_overwrite_the_source(qtbot: QtBot, tmp_path: Path) -> None:
    source = tmp_path / "E03.yaml"
    shutil.copy(SCENARIO_DIR / "E03.yaml", source)
    win = window(qtbot, source)
    assert not win.export_to(source)
    assert "No se puede" in win.notice.text()


def test_remix_counts_peers_back_from_the_earlier_round(qtbot: QtBot) -> None:
    win = window(qtbot, SCENARIO_DIR / "E01.yaml")
    assert win.apply(
        lambda: edits.deposit(win.session, 300_000, FounderClass.F2F_ANON, None)
    )
    first = win.selected_coins()
    assert win.apply(lambda: edits.coinjoin(win.session, first, 100_000, 1, 20, 10))
    mixed = win.selected_coins()[:1]
    assert win.apply(
        lambda: edits.coinjoin(win.session, mixed, 100_000, 1, 20, 10, remixed=3)
    )
    remix = win.session.wallet.transactions[-1]
    assert remix.round is not None
    earlier = win.session.wallet.transactions[-2].id
    assert remix.round.foreign_from == {earlier: {100_000: 3}}


def test_dialogs_collect_their_fields(qtbot: QtBot) -> None:
    deposit = DepositDialog("es")
    qtbot.addWidget(deposit)
    deposit.amount.setValue(12_345)
    deposit.cls.setCurrentIndex(deposit.cls.findData(FounderClass.P2P_TRACE.value))
    deposit.provider.setText(" Bisq ")
    spec = deposit.spec()
    assert deposit.cls.currentIndex() > 0
    assert (spec.amount, spec.cls, spec.provider) == (
        12_345,
        FounderClass.P2P_TRACE,
        "Bisq",
    )
    rnd = RoundDialog("es", total=250_000)
    qtbot.addWidget(rnd)
    assert rnd.spec().denomination == 100_000 and rnd.spec().coordinator is None


def test_an_unlabelled_deposit(qtbot: QtBot) -> None:
    deposit = DepositDialog("es")
    qtbot.addWidget(deposit)
    assert deposit.spec().cls is None


def test_round_dialog_shows_the_change_left(qtbot: QtBot) -> None:
    rnd = RoundDialog("es", total=400_000)
    qtbot.addWidget(rnd)
    rnd.denomination.setValue(100_000)
    rnd.own_outputs.setValue(3)
    assert (
        rnd.change_left() == 100_000 and "cambio de 100.000 sats" in rnd.change.text()
    )
    rnd.denomination.setValue(133_000)
    rnd.fee.setValue(1_000)
    assert rnd.change_left() == 0 and "Sin cambio" in rnd.change.text()
    rnd.own_outputs.setValue(4)
    assert rnd.change_left() < 0 and "Faltan" in rnd.change.text()
