"""The demo simulator."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QGraphicsView, QWidget
from pytestqt.qtbot import QtBot
from scenario_loader import SCENARIO_DIR, Case, CaseKind, load_all

from thegreycow.cli import EXIT_OK, main
from thegreycow.gui.app import DemoWindow
from thegreycow.gui.common import short
from thegreycow.gui.session import (
    ACTIVE,
    draft,
    open_file,
    open_source,
)
from thegreycow.gui.strings import tr

Capture = pytest.CaptureFixture[str]
ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = load_all()
SPEND_CASES = [
    (s.path, c) for s in SCENARIOS for c in s.cases if c.kind is CaseKind.SPEND
]


PROFILE = "standard"
"""The active profile of the examples: the default one."""


def use_profile(win: DemoWindow, name: str) -> None:
    """Make ``name`` the active profile, as the settings window does."""
    before = draft(win.session)
    win.save_settings(before, before.pick(name))


def window(qtbot: QtBot, path: Path) -> DemoWindow:
    win = DemoWindow([open_file(path)], "es")
    qtbot.addWidget(win)
    return win


def cli_eval(path: Path, case: Case, profile: str, capsys: Capture) -> str:
    args = ["eval", str(path), "--coins", ",".join(case.coins), "--profile", profile]
    if case.height is not None:
        args += ["--height", str(case.height)]
    if case.destination is not None:
        args += ["--to", case.destination]
    capsys.readouterr()
    main(args)
    return capsys.readouterr().out.rstrip("\n")


@pytest.mark.parametrize(
    ("path", "case"),
    SPEND_CASES,
    ids=[f"{p.stem}-{c.name}" for p, c in SPEND_CASES],
)
def test_bench_says_what_the_cli_says(
    qtbot: QtBot, capsys: Capture, path: Path, case: Case
) -> None:
    win = window(qtbot, path)
    if case.destination is not None:
        win.destination.setText(case.destination)
        win.destination.editingFinished.emit()
    if case.height is not None:
        win.height_box.setValue(case.height)
    win.select_coins(case.coins)
    position = {row.coin: i for i, row in enumerate(win.model.rows)}
    assert win.selected_coins() == sorted(case.coins, key=position.__getitem__)
    shown = win.bench_view.toPlainText()
    assert shown == cli_eval(path, case, PROFILE, capsys)
    expected = case.expected.get(PROFILE, {})
    if "verdict" in expected:
        assert win.report is not None
        assert win.report.verdict.name.lower() == expected["verdict"]


def test_every_example_opens(qtbot: QtBot) -> None:
    sessions = open_source(None)
    assert len(sessions) == len(SCENARIOS) == 41
    win = DemoWindow(sessions, "es")
    qtbot.addWidget(win)
    for i, session in enumerate(sessions):
        win.pick_example(i)
        assert win.session is session
        assert session.title in win.windowTitle()
        assert win.model.rowCount() == len(session.wallet_file.wallet.unspent())


def test_the_tree_tab_shows_the_genome_of_the_active_profile(qtbot: QtBot) -> None:
    win = window(qtbot, SCENARIO_DIR / "E05.yaml")
    win.select_coins(["m2"])
    text = win.genome_view.toPlainText()
    assert text == "\n".join(win.session.genome_text("m2", PROFILE))
    assert win.genome_title.text() == "Genoma de m2"


def test_selector_lists_the_best_combinations(qtbot: QtBot, capsys: Capture) -> None:
    win = window(qtbot, SCENARIO_DIR / "E09.yaml")
    win.amount.setValue(10_000)
    win.feerate.setValue(2.0)
    win.search.click()
    text = win.choices.text()
    selection = win.session.select(10_000, 2.0, "standard")
    assert selection.proposals
    assert text.count("Opción ") == len(selection.proposals)
    assert len(win.choices.cards) == len(selection.proposals)
    for card, prop in zip(win.choices.cards, selection.proposals, strict=True):
        assert card.coins == prop.coins
        for line in prop.report.explanations:
            assert line in text


def test_clicking_an_option_selects_its_coins(qtbot: QtBot) -> None:
    win = window(qtbot, SCENARIO_DIR / "E09.yaml")
    win.amount.setValue(10_000)
    win.search.click()
    cards = win.choices.cards
    assert cards
    for card in cards:
        QTest.mouseClick(card, Qt.MouseButton.LeftButton)
        assert sorted(win.selected_coins()) == sorted(card.coins)
        assert [c.chosen for c in cards] == [c is card for c in cards]
        assert win.report is not None
    win.select_coins([])
    assert not any(c.chosen for c in cards)


def test_the_demo_never_writes_the_wallet(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "E03.yaml"
    shutil.copy(SCENARIO_DIR / "E03.yaml", path)
    before = path.read_bytes()
    win = window(qtbot, path)
    win.select_coins([row.coin for row in win.model.rows])
    win.search.click()
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["E03.yaml"]


def test_tgc_demo_opens_the_window(
    monkeypatch: pytest.MonkeyPatch, capsys: Capture
) -> None:
    from thegreycow.gui import app

    seen: list[tuple[Path | None, str]] = []

    def fake_main(path: Path | None, lang: str) -> int:
        seen.append((path, lang))
        return EXIT_OK

    monkeypatch.setattr(app, "main", fake_main)
    assert main(["demo", str(SCENARIO_DIR / "E01.yaml")]) == EXIT_OK
    assert seen == [(SCENARIO_DIR / "E01.yaml", "es")]


def test_tree_draws_coins_rounds_and_blind_edges(qtbot: QtBot) -> None:
    from PySide6.QtCore import Qt

    from thegreycow.core import EdgeKind, tx_key

    win = window(qtbot, SCENARIO_DIR / "E02.yaml")
    coin = max(win.model.rows, key=lambda r: len(win.session.tree(r.coin).nodes)).coin
    win.select_coins([coin])
    tree = win.session.tree(coin)
    view = win.tree_view
    assert set(view.nodes) == {n.coin for n in tree.nodes}
    assert set(view.txs) == {t.id for t in tree.txs}
    blind = {e.child for e in tree.edges if e.kind is EdgeKind.BLIND}
    assert blind
    for (a, b), item in view.edges.items():
        dashed = item.pen().style() is Qt.PenStyle.DashLine
        assert dashed == (a.startswith("tx:") and b in blind)
    assert {tx_key(t.id) for t in tree.txs} <= {a for a, _ in view.edges} | {
        b for _, b in view.edges
    }


def test_clicking_a_coin_in_the_tree_shows_its_genome(qtbot: QtBot) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    win = window(qtbot, SCENARIO_DIR / "E02.yaml")
    win.show()
    qtbot.waitExposed(win)
    coin = win.model.rows[0].coin
    win.select_coins([coin])
    win.tabs.setCurrentIndex(win.tab("tab_tree"))
    tree = win.session.tree(coin)
    parent = next(n.coin for n in tree.nodes if n.coin != coin)
    view = win.tree_view
    view.fit()
    where = view.mapFromScene(view.nodes[parent].scenePos())
    with qtbot.waitSignal(view.coinPicked, timeout=2000) as signal:
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=where)
    assert signal.args == [parent]
    shown = win.genome_view.toPlainText().splitlines()
    assert shown == win.session.genome_text(parent, ACTIVE)


def test_the_strip_shows_the_max_of_tgc_max(qtbot: QtBot, capsys: Capture) -> None:
    import json

    path = SCENARIO_DIR / "E09.yaml"
    win = window(qtbot, path)
    capsys.readouterr()
    main(["max", str(path), "--feerate", "2", "--profile", PROFILE, "--json"])
    data = json.loads(capsys.readouterr().out)
    strip = win.strip
    assert strip.cell("max_total").amount == data["total"]
    assert strip.cell("max_spendable").amount == data["spendable"]
    for row, answer in (
        ("max_no_block", "no_block"),
        ("max_no_serious", "no_serious"),
        ("max_no_warning", "no_warning"),
    ):
        cell = strip.cell(row)
        if data[answer] is None:
            assert cell.amount is None and cell.coins == ()
        else:
            assert cell.amount == data[answer]["amount"]
            assert list(cell.coins) == data[answer]["coins"]
    before = strip.title.text()
    win.feerate.setValue(50.0)
    assert strip.title.text() != before and "50,0 sat/vB" in strip.title.text()


def test_clicking_a_maximum_selects_its_coins(qtbot: QtBot) -> None:
    from thegreycow.gui.maxtable import ROWS

    win = window(qtbot, ROOT / "examples" / "cartera-variada.yaml")
    strip = win.strip
    for row, button in zip(ROWS, strip.buttons, strict=True):
        cell = strip.cell(row)
        if not cell.coins:
            assert not button.isEnabled()
            continue
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert sorted(win.selected_coins()) == sorted(cell.coins)
        assert row in strip.marked()


def test_a_different_selection_in_the_list_unmarks_the_maximum(qtbot: QtBot) -> None:
    win = window(qtbot, ROOT / "examples" / "cartera-variada.yaml")
    strip = win.strip
    picked = strip.cell("max_no_block")
    strip.buttons[2].click()
    assert "max_no_block" in strip.marked()
    # Every figure with exactly these coins is marked, and only those.
    for row in strip.marked():
        assert set(strip.cell(row).coins) == set(picked.coins)
    win.select_coins([picked.coins[0]])
    assert "max_no_block" not in strip.marked()


def test_pockets_tab_says_what_tgc_pockets_says(qtbot: QtBot, capsys: Capture) -> None:
    path = ROOT / "examples" / "cartera-variada.yaml"
    win = window(qtbot, path)
    for profile in ("standard", "strict", "economy"):
        use_profile(win, profile)
        capsys.readouterr()
        main(["pockets", str(path), "--profile", profile])
        cli = capsys.readouterr().out
        result = win.pocket_result
        assert len(win.pocket_list.cards) == len(result.pockets)
        text = win.pocket_list.text()
        for n, (card, pocket) in enumerate(
            zip(win.pocket_list.cards, result.pockets, strict=True), start=1
        ):
            assert card.coins == pocket.coins
            assert f"Bolsillo {n} " in text
            for coin in pocket.coins:
                assert win.model.pockets[coin][0] == f"B{n}"
        for apart in result.apart:
            assert apart.coin not in win.model.pockets
            assert f"Aparte: {apart.coin} " in text
        for line in cli.splitlines():
            if line.startswith(("Bolsillo", "Aparte")):
                assert line in text


def test_clicking_a_pocket_selects_its_coins_and_marks_the_tree(
    qtbot: QtBot,
) -> None:
    win = window(qtbot, ROOT / "examples" / "cartera-variada.yaml")
    cards = win.pocket_list.cards
    for card in cards:
        QTest.mouseClick(card, Qt.MouseButton.LeftButton)
        assert sorted(win.selected_coins()) == sorted(card.coins)
        assert [c.chosen for c in cards] == [c is card for c in cards]
        last = win.selected_coins()[-1]
        badge = win.tree_view.nodes[last].badge
        assert badge is not None
    win.select_coins(["d12:0"])  # apart: no pocket, no badge
    assert not any(c.chosen for c in cards)
    assert win.tree_view.nodes["d12:0"].badge is None


def test_exclusions_tab_says_what_tgc_exclusions_says(
    qtbot: QtBot, capsys: Capture
) -> None:
    import json

    path = ROOT / "examples" / "cartera-variada.yaml"
    win = window(qtbot, path)
    panel = win.exclusion_panel
    for profile in ("standard", "strict", "economy"):
        use_profile(win, profile)
        capsys.readouterr()
        main(["exclusions", str(path), "--profile", profile, "--json"])
        data = json.loads(capsys.readouterr().out)
        hard = [e["coin"] for e in data["excluded"] if e["hard"]]
        soft = [e["coin"] for e in data["excluded"] if not e["hard"]]
        assert panel.rows == hard + soft
        assert len(panel.calls()) == len(data["rpc"])
        panel.select_keep.click()
        assert sorted(win.selected_coins()) == sorted(data["keep_soft"])
    panel.wasabi_wallet.setText("w1")
    assert all(line.endswith(" http://127.0.0.1:37128/w1") for line in panel.calls())
    panel.copy.click()
    from PySide6.QtGui import QGuiApplication

    assert QGuiApplication.clipboard().text().splitlines() == panel.calls()
    n = len(panel.calls())
    assert win.status.text() == (
        f"Copiadas {n} llamadas: excluyen en Wasabi las {n} monedas de la tabla."
    )
    panel.table.cellClicked.emit(0, 0)
    assert win.selected_coins() == [panel.rows[0]]


def test_a_different_selection_in_the_list_unmarks_the_exclusion(
    qtbot: QtBot,
) -> None:
    win = window(qtbot, ROOT / "examples" / "cartera-variada.yaml")
    panel = win.exclusion_panel
    assert len(panel.rows) >= 2
    first, second = panel.rows[:2]
    rect = panel.table.visualRect(panel.table.model().index(0, 0))
    QTest.mouseClick(
        panel.table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center()
    )
    assert win.selected_coins() == [first]
    assert panel.marked() == [first]
    other = next(row.coin for row in win.model.rows if row.coin not in panel.rows)
    win.select_coins([other])
    assert panel.marked() == []
    win.select_coins([first, second])
    assert panel.marked() == [first, second]
    win.select_coins([])
    assert panel.marked() == []


def tick(win: DemoWindow, coin: str, on: bool = True) -> None:
    """Tick or untick a coin's "not in the Selector" box, as a click does."""
    from thegreycow.gui.window import SKIP_INDEX

    row = [r.coin for r in win.model.rows].index(coin)
    state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
    index = win.model.index(row, SKIP_INDEX)
    assert win.model.flags(index) & Qt.ItemFlag.ItemIsUserCheckable
    assert win.model.setData(index, state, Qt.ItemDataRole.CheckStateRole)


def test_a_ticked_coin_is_never_proposed(qtbot: QtBot) -> None:
    """A ticked coin is never proposed and never changes the budget or the pockets."""
    path = ROOT / "examples" / "cartera-variada.yaml"
    win = window(qtbot, path)
    win.amount.setValue(500_000)
    win.feerate.setValue(2.0)
    win.search.click()
    first = win.choices.cards[0].coins[0]
    pockets_before = win.pocket_list.text()
    win.select_coins([first])
    bench_before = win.bench_view.toPlainText()
    tick(win, first)
    assert win.skipped == {first}
    win.search.click()
    assert win.choices.cards
    assert all(first not in card.coins for card in win.choices.cards)
    assert "Sin usar por elección tuya:" in win.choices.text()
    win.select_coins([first])
    assert win.bench_view.toPlainText() == bench_before
    assert win.pocket_list.text() == pockets_before
    tick(win, first, on=False)
    win.search.click()
    assert win.choices.cards[0].coins[0] == first
    # Nothing is kept: a new window starts with every box unticked.
    tick(win, first)
    again = window(qtbot, path)
    assert again.skipped == set()


def test_tree_of_several_coins_marks_what_they_share(qtbot: QtBot) -> None:
    """The tree of several coins marks what they share."""
    win = window(qtbot, SCENARIO_DIR / "E02.yaml")
    coins = [r.coin for r in win.model.rows]
    win.select_coins(coins[:1])
    view = win.tree_view
    assert all(item.shared is None for item in view.nodes.values())
    assert all(item.shared is None for item in view.txs.values())
    win.select_coins(coins)
    tree = win.session.tree(win.selected_coins())
    assert set(view.nodes) == {n.coin for n in tree.nodes}
    assert set(view.txs) == {t.id for t in tree.txs}
    shared = [t for t in tree.txs if t.reaches > 1]
    assert shared
    for tx in tree.txs:
        assert (view.txs[tx.id].shared is not None) == (tx.reaches > 1)
    for node in tree.nodes:
        assert (view.nodes[node.coin].shared is not None) == (node.reaches > 1)
        target = node.coin in coins
        assert (view.nodes[node.coin].pen().widthF() >= 3.0) == (
            target or node.reaches > 1
        )
    # The genome still shows one coin: the last one clicked.
    assert win.shown in coins
    assert short(win.shown) in win.genome_title.text()


def test_a_coin_lights_its_path_and_dims_the_rest(qtbot: QtBot) -> None:
    """One coin lights its path and dims the rest."""
    from thegreycow.gui.tree import DIM

    win = window(qtbot, SCENARIO_DIR / "E02.yaml")
    win.select_coins([r.coin for r in win.model.rows])
    view = win.tree_view
    assert all(item.opacity() == 1.0 for item in view.nodes.values())
    coin = win.selected_coins()[-1]
    view.pin(coin)
    path = view.path_of(coin)
    for c, box in view.nodes.items():
        assert box.opacity() == (1.0 if c in path else DIM)
    for (a, b), edge in view.edges.items():
        assert edge.opacity() == (1.0 if a in path and b in path else DIM)
    assert any(box.opacity() == DIM for box in view.nodes.values())
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view.pinned is None
    assert all(item.opacity() == 1.0 for item in view.nodes.values())


def test_the_tree_is_usable_with_the_keyboard(qtbot: QtBot) -> None:
    win = window(qtbot, SCENARIO_DIR / "E02.yaml")
    win.show()
    qtbot.waitExposed(win)
    win.tabs.setCurrentIndex(win.tab("tab_tree"))
    coin = max(win.model.rows, key=lambda r: len(win.session.tree(r.coin).nodes)).coin
    win.select_coins([coin])
    view = win.tree_view
    view.setFocus()
    QTest.keyClick(view, Qt.Key.Key_Down)
    assert view.focused == coin and view.pinned == coin
    assert view.ring is not None
    QTest.keyClick(view, Qt.Key.Key_Up)
    parent = view.focused
    assert parent != coin and parent in view.path_of(coin)
    with qtbot.waitSignal(view.coinPicked, timeout=2000) as signal:
        QTest.keyClick(view, Qt.Key.Key_Return)
    assert signal.args == [parent]
    assert short(parent) in win.genome_title.text()
    QTest.keyClick(view, Qt.Key.Key_Down)
    assert view.focused in view.children_coins(parent) or view.focused == coin
    before = view.transform().m11()
    QTest.keyClick(view, Qt.Key.Key_Plus)
    assert view.transform().m11() > before
    QTest.keyClick(view, Qt.Key.Key_0)
    assert view.transform().m11() <= 1.0


def test_clicking_the_background_stops_lighting(qtbot: QtBot) -> None:
    win = window(qtbot, SCENARIO_DIR / "E02.yaml")
    win.show()
    qtbot.waitExposed(win)
    win.tabs.setCurrentIndex(win.tab("tab_tree"))
    win.select_coins([win.model.rows[0].coin])
    view = win.tree_view
    view.pin(win.model.rows[0].coin)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    assert view.pinned is None


def zoomed_tree(qtbot: QtBot) -> DemoWindow:
    win = window(qtbot, ROOT / "examples" / "cartera-variada.yaml")
    win.resize(1400, 900)
    win.show()
    qtbot.waitExposed(win)
    win.tabs.setCurrentIndex(win.tab("tab_tree"))
    win.select_coins([r.coin for r in win.model.rows])
    view = win.tree_view
    for _ in range(14):
        view.zoom(1.15)
    return win


def wheel(view: QGraphicsView, phase: Qt.ScrollPhase, dy: int) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    centre = QPointF(view.viewport().rect().center())
    event = QWheelEvent(
        centre,
        QPointF(view.viewport().mapToGlobal(centre.toPoint())),
        QPoint(0, dy),
        QPoint(0, dy),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        phase,
        False,
    )
    QApplication.sendEvent(view.viewport(), event)


def test_zooming_in_lasts_and_the_drawing_can_be_moved(qtbot: QtBot) -> None:
    """Zooming in brought scroll bars, whose resize fitted the drawing again
    and undid the zoom."""
    win = zoomed_tree(qtbot)
    view = win.tree_view
    assert view.transform().m11() > 1.0
    bar = view.horizontalScrollBar()
    assert bar.maximum() > 0
    before = bar.value()
    QTest.keyClick(view, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert bar.value() > before
    assert view.focused is None  # Shift moves the drawing, not the coin
    win.resize(1300, 850)
    qtbot.wait(10)
    assert view.transform().m11() > 1.0
    QTest.keyClick(view, Qt.Key.Key_0)
    assert view.fitting and view.transform().m11() <= 1.0


def test_touchpad_scrolls_and_wheel_zooms(qtbot: QtBot) -> None:
    win = zoomed_tree(qtbot)
    view = win.tree_view
    scale = view.transform().m11()
    bar = view.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    before = bar.value()
    wheel(view, Qt.ScrollPhase.ScrollUpdate, -120)
    assert bar.value() > before
    assert view.transform().m11() == scale
    wheel(view, Qt.ScrollPhase.NoScrollPhase, 120)
    assert view.transform().m11() > scale


# Help texts shown after an information button.

HELP_KEYS = (
    "legend",
    "pockets_about",
    "cuts_about",
    "excl_about",
    "strip_tip",
    "set_mix_about",
    "set_sisters_about",
    "set_r1_about",
    "proxy_note",
)
"""Explanations that live behind an "i", never in a label."""


def check_help(widget: QWidget, keys: tuple[str, ...]) -> None:
    """Every ``keys`` text is behind an "i" of ``widget``, and no label
    shows it."""
    from PySide6.QtWidgets import QLabel

    from thegreycow.gui.common import InfoButton

    every = {tr(k, "es") for k in HELP_KEYS}
    shown = {label.text() for label in widget.findChildren(QLabel)}
    assert not shown & every
    behind = {b.text_ for b in widget.findChildren(InfoButton)}
    assert {tr(k, "es") for k in keys} <= behind


def test_the_window_keeps_long_explanations_behind_an_i(qtbot: QtBot) -> None:
    win = window(qtbot, ROOT / "examples" / "cartera-variada.yaml")
    check_help(
        win, ("legend", "pockets_about", "cuts_about", "excl_about", "strip_tip")
    )


def test_settings_keep_long_explanations_behind_an_i(qtbot: QtBot) -> None:
    from thegreycow.gui.session import draft
    from thegreycow.gui.settings import SettingsDialog

    win = window(qtbot, ROOT / "examples" / "cartera-variada.yaml")
    dlg = SettingsDialog(draft(win.session), "es")
    qtbot.addWidget(dlg)
    check_help(dlg, ("set_mix_about", "set_sisters_about", "set_r1_about"))


def test_an_info_button_shows_its_text_by_hover_click_and_keyboard(
    qtbot: QtBot,
) -> None:
    from thegreycow.gui.common import InfoRow

    row = InfoRow("Resumen.", "Todo lo demás.", "es")
    qtbot.addWidget(row)
    button = row.info
    assert button.toolTip() == "Todo lo demás."
    assert button.accessibleName() == "Más información"
    assert button.accessibleDescription() == "Todo lo demás."
    assert button.focusPolicy() == Qt.FocusPolicy.StrongFocus
    shown: list[str] = []
    button.show_text = lambda: shown.append(button.text_)  # type: ignore[method-assign]
    button.clicked.disconnect()
    button.clicked.connect(button.show_text)
    row.show()
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    assert shown == ["Todo lo demás."]
    row.set_texts("Solo esto.", "")
    assert button.isHidden() and row.text().startswith("Solo esto.")


def test_redrawing_the_tree_retires_the_old_scene(qtbot: QtBot) -> None:
    """Releasing the old items after scene.clear() crashed on a real display
    when the selection changed: each drawing gets a new scene,
    and the old one is deleted whole once Qt is done with the event."""
    from PySide6.QtCore import QCoreApplication, QEvent
    from shiboken6 import isValid

    win = window(qtbot, ROOT / "examples" / "cartera-completa.yaml")
    view = win.tree_view
    win.select_coins([r.coin for r in win.model.rows])
    old = view.scene()
    old_items = list(view.nodes.values())
    win.select_coins([win.model.rows[3].coin])
    assert view.scene() is not old
    assert set(view.nodes) <= {
        n.coin for n in win.session.tree(win.selected_coins()).nodes
    }
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(old)
    assert not any(isValid(item) for item in old_items)
