"""The "Roundtrips" tab."""

from __future__ import annotations

from scenario_loader import SCENARIO_DIR

from thegreycow.gui.app import DemoWindow
from thegreycow.gui.session import open_file


def test_the_tab_shows_the_cuts_and_plans(qtbot) -> None:  # type: ignore[no-untyped-def]
    win = DemoWindow([open_file(SCENARIO_DIR / "E31.yaml")], "es")
    qtbot.addWidget(win)
    panel = win.cut_panel
    text = panel.overview.text()
    assert "Roundtrip c1 (fedimint): vuelto." in text
    assert "es fuerte" in text
    assert "Ajustes de roundtrips" in text
    (cut,) = panel.overview.cards
    cut.picked.emit(cut.coins)
    picked = set(win.selected_coins())
    assert picked and picked <= set(cut.coins)

    panel.amount.setValue(150_000)
    panel.make_plan()
    text = panel.plan_view.text()
    assert "Opción 1: grupo" in text
    assert "envía 2 monedas a un roundtrip con fedimint" in text
    assert len(panel.plan_view.cards) == len(panel.plans) >= 1
    first = panel.plan_view.cards[0]
    first.picked.emit(first.coins)
    assert set(win.selected_coins()) == {"n1", "n2"}
    assert first.chosen

    panel.amount.setValue(2_000_000)
    panel.make_plan()
    assert panel.plan_view.cards == []
    assert "Ningún roundtrip" in panel.plan_view.text()


def test_the_planned_payment_shows_what_to_cut(qtbot) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace
    from pathlib import Path

    win = DemoWindow([open_file(SCENARIO_DIR / "E31.yaml")], "es")
    qtbot.addWidget(win)
    assert "No hay un pago grande previsto" in win.cut_panel.advice.text()

    path = Path(__file__).parents[2] / "examples" / "cartera-completa.yaml"
    win = DemoWindow([open_file(path)], "es")
    qtbot.addWidget(win)
    panel = win.cut_panel
    text = panel.advice.text()
    assert "El pago grande previsto (2.400.000 sats) no cabe sin bloqueo" in text
    assert "Con un roundtrip sí cabe, por unos" in text
    assert len(panel.advice.cards) == len(panel.advised) == 2
    first = panel.advice.cards[0]
    first.picked.emit(first.coins)
    assert set(win.selected_coins()) == set(first.coins)

    wallet, profile = panel._source()  # type: ignore[misc]
    small = replace(wallet, settings=replace(wallet.settings, planned_payment=1000))
    panel._advise(small, profile)
    assert "cabe sin roundtrip" in panel.advice.text()
    assert panel.advice.cards == []


def test_the_selector_offers_a_cut_when_nothing_goes_out(qtbot) -> None:  # type: ignore[no-untyped-def]
    from pathlib import Path

    path = Path(__file__).parents[2] / "examples" / "cartera-completa.yaml"
    win = DemoWindow([open_file(path)], "es")
    qtbot.addWidget(win)
    win.amount.setValue(1_000_000)
    win._run_selector()
    assert "Roundtrip 1" not in win.choices.text()
    win.amount.setValue(2_400_000)
    win._run_selector()
    text = win.choices.text()
    assert "No hay ninguna combinación que pague 2.400.000 sats" in text
    assert "Con un roundtrip sí se podría" in text
    assert (
        "quieres pagar 2.400.000 sats y, sin un roundtrip, caben como mucho "
        "2.378.692 sin bloqueo"
    ) in text
    assert "Roundtrip 1: grupo" in text and "Roundtrip 2: grupo" in text
    cut = win.choices.cards[-1]
    cut.picked.emit(cut.coins)
    assert set(win.selected_coins()) == set(cut.coins)
