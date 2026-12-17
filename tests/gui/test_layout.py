"""Menus, toolbar, status bar, notice and keyboard of the windows."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu, QToolBar, QToolButton
from pytestqt.qtbot import QtBot

from thegreycow.gui.app import DemoWindow
from thegreycow.gui.colours import GREEN, tint
from thegreycow.gui.session import open_file, open_source
from thegreycow.gui.wallet import WalletWindow

from .test_settings import dialog
from .test_wallet import data_dir, window  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[2]


def demo(qtbot: QtBot) -> DemoWindow:
    win = DemoWindow([open_file(ROOT / "examples" / "cartera-variada.yaml")], "es")
    qtbot.addWidget(win)
    return win


def menus(win: DemoWindow | WalletWindow) -> dict[str, list[str]]:
    """The keys of the orders in each menu of the bar, by menu title."""
    keys = {act: key for key, act in win.actions_.items()}
    shown = {}
    for entry in win.menuBar().actions():
        menu = entry.menu()
        assert isinstance(menu, QMenu)
        shown[entry.text()] = [keys[a] for a in menu.actions() if a in keys]
    return shown


def test_every_order_of_the_wallet_is_in_a_menu(
    qtbot: QtBot,
    data_dir: Path,  # noqa: F811
) -> None:
    win = window(qtbot, data_dir)
    shown = menus(win)
    assert list(shown) == ["&Cartera", "&Monedas", "A&yuda"]
    assert set(win.actions_) == {k for keys in shown.values() for k in keys}
    assert "act_reveal" in shown["&Monedas"]


def test_no_toolbar_and_sync_in_the_status_bar(
    qtbot: QtBot,
    data_dir: Path,  # noqa: F811
) -> None:
    """Each order in one visible place: one profile, a strip of maximums and
    no toolbar."""
    win = window(qtbot, data_dir)
    assert not win.findChildren(QToolBar)
    assert win.sync_button.defaultAction() is win.actions_["act_sync"]
    assert win.sync_button.parent() is not None
    right_click = [win.actions_["act_label"], win.actions_["act_reveal"]]
    assert win.table.actions() == right_click
    assert win.table.contextMenuPolicy() is Qt.ContextMenuPolicy.ActionsContextMenu


def test_the_demo_has_its_editor_in_a_menu_and_the_right_click(qtbot: QtBot) -> None:
    win = demo(qtbot)
    edits = ["edit_deposit", "edit_round", "edit_payment", "edit_consolidation"]
    assert menus(win)["&Supuestos"] == [*edits, "edit_undo"]
    assert not win.findChildren(QToolBar)
    spends = [win.actions_[k] for k in edits[1:]]
    assert win.table.actions() == spends
    assert win.actions_["edit_undo"].shortcut().toString() == "Ctrl+Z"


def test_the_tabs_come_in_three_blocks(qtbot: QtBot) -> None:
    win = demo(qtbot)
    titles = [win.tabs.tabText(i) for i in range(win.tabs.count())]
    assert titles == [
        "Selector",
        "Bolsillos",
        "Banco de gasto",
        "Roundtrips",
        "Exclusiones",
        "Árbol",
    ]


def test_an_error_stays_in_the_notice_until_something_goes_well(
    qtbot: QtBot,
    data_dir: Path,  # noqa: F811
) -> None:
    win = window(qtbot, data_dir)
    win.amount.setValue(1_000)
    assert not win.write_psbt(data_dir / "x.psbt")
    assert "destino" in win.notice.text()
    win._coins_picked(["aa:0"])  # another order, which goes well
    assert win.notice.text() == ""
    assert "aa:0" in win.status.text()


def test_the_notice_closes_with_its_button(qtbot: QtBot) -> None:
    win = demo(qtbot)
    win.fail("No se puede: prueba")
    assert win.notice.text() == "No se puede: prueba"
    close = win.notice.findChild(QToolButton)
    assert close is not None
    close.click()
    assert win.notice.text() == ""


def test_the_coin_shown_is_the_current_row(qtbot: QtBot) -> None:
    """Several selected: the genome is the one clicked last, not the lowest
    of the list."""
    win = demo(qtbot)
    first, second = (row.coin for row in win.model.rows[:2])
    win.select_coins([first, second])
    assert win.shown == second
    chosen = win.table.selectionModel()
    flags = chosen.SelectionFlag.NoUpdate
    chosen.setCurrentIndex(win.model.index(0, 0), flags)
    assert win.shown == first
    assert first in win.genome_view.toPlainText()


def test_a_card_answers_the_keyboard(qtbot: QtBot) -> None:
    win = demo(qtbot)
    card = win.pocket_list.cards[0]
    assert card.focusPolicy() is Qt.FocusPolicy.StrongFocus
    win.select_coins([])
    QTest.keyClick(card, Qt.Key.Key_Space)
    assert sorted(win.selected_coins()) == sorted(card.coins)
    assert card.accessibleName()


def test_one_reset_for_the_profile_tabs(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    assert dlg.buttons.buttons().count(dlg.reset_button) == 1
    assert "Mezclas" in dlg.reset_button.toolTip()
    titles = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
    assert "Comisiones" in titles and "Red y Wasabi" in titles


def test_a_tint_follows_the_theme(qtbot: QtBot) -> None:
    app = QGuiApplication.instance()
    assert isinstance(app, QGuiApplication)
    light = app.palette()
    try:
        dark = QPalette(light)
        dark.setColor(QPalette.ColorRole.Base, QColor("#202020"))
        app.setPalette(dark)
        assert tint(GREEN).lightness() < 80
    finally:
        app.setPalette(light)
    light_base = QColor(light.color(QPalette.ColorRole.Base))
    if light_base.lightness() > 200:
        assert tint(GREEN).lightness() > 150


def test_the_examples_are_in_the_wallet_menu(qtbot: QtBot) -> None:
    win = DemoWindow(open_source(None), "es")
    qtbot.addWidget(win)
    wallet = win.menuBar().actions()[0].menu()
    assert isinstance(wallet, QMenu)
    examples = wallet.actions()[0].menu()
    assert isinstance(examples, QMenu)
    assert examples.actions() == win.examples.actions()
    assert len(examples.actions()) == len(win.sessions)
    examples.actions()[2].trigger()
    assert win.session is win.sessions[2]
    assert win.examples.actions()[2].isChecked()
    assert win.sessions[2].title in win.windowTitle()
