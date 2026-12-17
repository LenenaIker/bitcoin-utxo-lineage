"""Revealed coins in the app."""

from __future__ import annotations

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from thegreycow import datadir
from thegreycow.core.model.detect import ChainInput, ChainOutput, ChainTx
from thegreycow.gui.dialogs import RevealDialog, RevelationsDialog
from thegreycow.gui.real import RealWallet
from thegreycow.gui.wallet import WalletWindow
from thegreycow.revdata import Revelation
from thegreycow.store import Store
from thegreycow.sync import ChainSource
from thegreycow.sync import apply_chain as apply

from .test_wallet import PASSWORD, config, descriptors

A, B = "a" * 64, "b" * 64
CHAIN = [
    ChainTx(A, (ChainInput("x", 0),), (ChainOutput(0, 300_000, True),), 10),
    ChainTx(B, (ChainInput("y", 0),), (ChainOutput(0, 200_000, True),), 11),
]
FOREIGN = "bcrt1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qzf4jry"


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Two cash deposits."""
    path = tmp_path / "data"
    datadir.create(path, config(descriptors()[0]), PASSWORD)
    with Store.open_dir(path, PASSWORD) as store:
        apply(store, CHAIN, 20)
    monkeypatch.setattr(ChainSource, "chain_txs", lambda self: list(CHAIN))
    wallet = RealWallet(path, "es", PASSWORD)
    wallet.label(f"{A}:0", "F2F-anon:Ana")
    wallet.label(f"{B}:0", "F2F-anon:Bea")
    return path


def window(qtbot: QtBot, path: Path) -> WalletWindow:
    win = WalletWindow(RealWallet(path, "es", PASSWORD))
    qtbot.addWidget(win)
    return win


def groups(win: WalletWindow) -> dict[str, str]:
    return {row.coin: row.group for row in win.model.rows}


def test_reveal_counts_first_and_writes_only_after_yes(
    qtbot: QtBot, data_dir: Path
) -> None:
    win = window(qtbot, data_dir)
    asked: list[str] = []

    def no(text: str) -> bool:
        asked.append(text)
        return False

    win.confirm = no  # type: ignore[method-assign]
    text = f"{A}:0\n{FOREIGN}\nnot a reference\n"
    assert not win.reveal("leak", text)
    assert "Nuevas: 1" in asked[0] and "no se guardan): 1" in asked[0]
    assert "Filas sin referencia: 1" in asked[0]
    assert win.wallet.revelations() == []
    assert groups(win)[f"{A}:0"] == "sin rastro"
    win.confirm = lambda text: True  # type: ignore[method-assign]
    assert win.reveal("leak", text)
    assert groups(win)[f"{A}:0"] == "identificado"
    assert groups(win)[f"{B}:0"] == "sin rastro"
    assert "Revelación leak: 1 nuevas" in win.status.text()
    with Store.open_dir(data_dir, PASSWORD) as store:
        labels = store.labels()
    assert labels is not None and FOREIGN not in str(labels.records)


def test_revealing_nothing_new_asks_nothing(qtbot: QtBot, data_dir: Path) -> None:
    win = window(qtbot, data_dir)
    win.confirm = lambda text: True  # type: ignore[method-assign]
    assert win.reveal("leak", f"{A}:0")
    win.confirm = lambda text: pytest.fail("asked")  # type: ignore[method-assign]
    assert not win.reveal("leak", f"{A}:0")
    assert "0 nuevas, 1 ya estaban" in win.status.text()


def test_a_bad_name_is_an_error_in_the_notice(qtbot: QtBot, data_dir: Path) -> None:
    win = window(qtbot, data_dir)
    assert not win.reveal("Mal Nombre", f"{A}:0")
    assert "no válido" in win.notice.text()


def test_undo_asks_and_restores(qtbot: QtBot, data_dir: Path) -> None:
    win = window(qtbot, data_dir)
    win.confirm = lambda text: True  # type: ignore[method-assign]
    assert win.reveal("leak", f"{A}:0")
    rows = win.wallet.revelations()
    assert rows == [Revelation("leak", 1, 1, 1)]
    win.confirm = lambda text: False  # type: ignore[method-assign]
    assert not win.drop_revelation("leak")
    assert groups(win)[f"{A}:0"] == "identificado"
    win.confirm = lambda text: True  # type: ignore[method-assign]
    assert win.drop_revelation("leak")
    assert groups(win)[f"{A}:0"] == "sin rastro"
    assert "1 marcas quitadas" in win.status.text()


def test_the_dialogs(qtbot: QtBot) -> None:
    dialog = RevealDialog([f"{A}:0"], "es", load=lambda: f"{B}:0")
    qtbot.addWidget(dialog)
    dialog.name.setText(" leak ")
    dialog.load_button.click()
    assert dialog.revelation() == "leak"
    assert dialog.refs_text() == f"{A}:0\n{B}:0"
    listed = RevelationsDialog([Revelation("leak", 2, 3, 1)], "es")
    qtbot.addWidget(listed)
    dropped: list[str] = []
    listed.drop.connect(dropped.append)
    listed.table.selectRow(0)
    listed.drop_button.click()
    assert dropped == ["leak"]
    empty = RevelationsDialog([], "es")
    qtbot.addWidget(empty)
    assert not empty.drop_button.isEnabled()
