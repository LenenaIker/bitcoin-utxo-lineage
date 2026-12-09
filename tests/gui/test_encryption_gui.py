"""The app on an encrypted data directory (plan v1.0, step 4)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot

from thegreycow import datadir
from thegreycow.gui import wallet as gui
from thegreycow.gui.dialogs import InitDialog
from thegreycow.gui.real import RealWallet
from thegreycow.gui.wallet import WalletWindow, open_wallet
from thegreycow.store import Store, WrongPassword
from thegreycow.sync import save_config

from .test_wallet import PASSWORD, config, data_dir, descriptors  # noqa: F401


@pytest.fixture
def boxes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The texts of the message boxes, which would block the tests."""
    shown: list[str] = []

    def box(parent: object, title: str, text: str) -> None:
        shown.append(text)

    monkeypatch.setattr(QMessageBox, "warning", box)
    monkeypatch.setattr(QMessageBox, "information", box)
    return shown


def typing(monkeypatch: pytest.MonkeyPatch, name: str, *answers: str | None) -> None:
    given: Iterator[str | None] = iter(answers)
    monkeypatch.setattr(gui, name, lambda *args: next(given))


def test_opening_asks_until_the_password_is_right(
    qtbot: QtBot,
    data_dir: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    boxes: list[str],
) -> None:
    typing(monkeypatch, "ask_password", "mala", PASSWORD)
    wallet = open_wallet(data_dir, "es")
    assert wallet is not None and wallet.password == PASSWORD
    assert len(boxes) == 1 and "Contraseña incorrecta" in boxes[0]
    typing(monkeypatch, "ask_password", None)
    assert open_wallet(data_dir, "es") is None


def test_creating_asks_for_a_password_twice(
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    boxes: list[str],
) -> None:
    path = tmp_path / "nuevo"
    answers = iter([1, 1])

    def run(dialog: InitDialog) -> int:
        dialog.descriptors.setPlainText(descriptors()[0])
        dialog.network.setCurrentIndex(dialog.network.findData("regtest"))
        first, second = dialog.password_fields
        first.setText("una")
        second.setText("otra" if not boxes else "una")
        return next(answers)

    monkeypatch.setattr(InitDialog, "exec", run)
    wallet = open_wallet(path, "es")
    assert boxes == ["Las dos contraseñas no coinciden."]
    assert wallet is not None and wallet.password == "una"
    with pytest.raises(WrongPassword):
        Store.open_dir(path, "")
    assert not datadir.is_plain(path)


def test_creating_without_a_password_warns(
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    boxes: list[str],
) -> None:
    def run(dialog: InitDialog) -> int:
        dialog.descriptors.setPlainText(descriptors()[0])
        dialog.network.setCurrentIndex(dialog.network.findData("regtest"))
        return 1

    monkeypatch.setattr(InitDialog, "exec", run)
    assert open_wallet(tmp_path / "nuevo", "es") is not None
    assert len(boxes) == 1 and "Sin contraseña" in boxes[0]


def test_changing_the_password(
    qtbot: QtBot,
    data_dir: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    win = WalletWindow(RealWallet(data_dir, "es", PASSWORD))
    qtbot.addWidget(win)
    assert not win.actions_["act_encrypt"].isVisible()
    assert win.actions_["act_password"].isVisible()
    typing(monkeypatch, "ask_new_password", None, "nueva")
    win.actions_["act_password"].trigger()
    assert win.wallet.password == PASSWORD
    win.actions_["act_password"].trigger()
    assert win.wallet.password == "nueva"
    assert "Contraseña cambiada" in win.status.text()
    win.reload()  # the window keeps working with the new one
    with pytest.raises(WrongPassword):
        Store.open_dir(data_dir, PASSWORD)


def test_encrypting_a_plain_directory(
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    boxes: list[str],
) -> None:
    path = tmp_path / "viejo"
    path.mkdir()
    db = sqlite3.connect(path / "tgc.sqlite")
    db.execute("CREATE TABLE start (x)")
    db.execute("DROP TABLE start")
    db.close()
    with Store.open_dir(path) as store:
        save_config(store, config(descriptors()[0]))
    wallet = open_wallet(path, "es")
    assert wallet is not None and not wallet.encrypted
    assert len(boxes) == 1 and "no está cifrado" in boxes[0]
    win = WalletWindow(wallet)
    qtbot.addWidget(win)
    typing(monkeypatch, "ask_new_password", "clave", "clave")
    asked: list[str] = []

    def no(text: str) -> bool:
        asked.append(text)
        return False

    win.confirm = no  # type: ignore[method-assign]
    win.actions_["act_encrypt"].trigger()
    assert "tgc.sqlite" in asked[0]
    assert datadir.is_plain(path) and not (path / datadir.ENCRYPTING).exists()
    assert "No se ha borrado nada" in win.status.text()
    win.confirm = lambda text: True  # type: ignore[method-assign]
    win.actions_["act_encrypt"].trigger()
    assert not datadir.is_plain(path)
    assert "Directorio cifrado" in win.status.text()
    assert not win.actions_["act_encrypt"].isVisible()
    assert win.actions_["act_password"].isVisible()
    win.reload()
    assert win.wallet.password == "clave"
