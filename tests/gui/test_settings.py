"""The settings window."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QSpinBox
from pytestqt.qtbot import QtBot

from thegreycow.core import BUILTIN_PROFILES, FounderClass, Group
from thegreycow.gui import settings as settings_module
from thegreycow.gui.app import DemoWindow
from thegreycow.gui.preferences import Draft
from thegreycow.gui.real import RealWallet
from thegreycow.gui.session import draft, open_source
from thegreycow.gui.settings import SettingsDialog
from thegreycow.gui.wallet import WalletWindow
from thegreycow.store import Store
from thegreycow.sync import load_config
from thegreycow.wallet_file import AppSettings

from .test_wallet import (
    PASSWORD,
    data_dir,  # noqa: F401  (fixture)
)


def dialog(qtbot: QtBot, start: Draft | None = None) -> SettingsDialog:
    if start is None:
        start = draft(open_source(None)[0])
    dlg = SettingsDialog(start, "es")
    qtbot.addWidget(dlg)
    return dlg


def spin(dlg: SettingsDialog, field: str) -> QDoubleSpinBox:
    """A numeric editor (QSpinBox has the same calls)."""
    return cast(QDoubleSpinBox, dlg.editors[field])


def box(dlg: SettingsDialog, field: str) -> QCheckBox:
    return cast(QCheckBox, dlg.editors[field])


def checked(dlg: SettingsDialog) -> list[str]:
    return [n for n, b in dlg.profile_buttons.items() if b.isChecked()]


def test_a_button_fills_the_settings(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    assert checked(dlg) == ["standard"]
    dlg.profile_buttons["economy"].click()
    assert checked(dlg) == ["economy"]
    assert spin(dlg, "a_min").value() == 5
    assert spin(dlg, "p_bit").value() == 500
    assert spin(dlg, "max_inputs").value() == 20
    assert dlg.state.text() == "Perfil: Ahorro."
    assert not dlg.reset_button.isEnabled()


def test_changing_a_setting_unselects_and_reset_selects(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    spin(dlg, "a_min").setValue(10)
    assert checked(dlg) == []
    assert dlg.is_marked("a_min")
    assert not dlg.is_marked("p_bit")
    assert "En el perfil: 20" in dlg.labels["a_min"].toolTip()
    assert dlg.state.text() == "Perfil: Por defecto, con 1 cambio."
    assert dlg.reset_button.isEnabled()
    dlg.reset_button.click()
    assert checked(dlg) == ["standard"]
    assert not dlg.is_marked("a_min")
    assert spin(dlg, "a_min").value() == 20


def test_advanced_fields_are_folded(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    assert dlg.advanced.isHidden()
    dlg.advanced_toggle.click()
    assert not dlg.advanced.isHidden()
    box(dlg, "r3_enabled").setChecked(False)
    assert not dlg.draft.profile.r3_enabled
    assert dlg.is_marked("r3_enabled")


def test_a_value_out_of_range_is_not_accepted(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    assert not dlg.set_value("a_min", 2)
    assert "entre 5 y 500" in dlg.error.text()
    assert dlg.draft.profile.a_min == 20
    dlg.advanced_toggle.click()
    spin(dlg, "info_below_bits").setValue(5.0)
    assert dlg.draft.profile.info_below_bits == 1.0
    assert spin(dlg, "info_below_bits").value() == 1.0
    assert "aviso fuerte (3 bits)" in dlg.error.text()
    spin(dlg, "a_min").setValue(10)
    assert dlg.error.text() == ""


def test_r1_is_changed_only_in_its_tab(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    assert not dlg.editors["r1_max_p"].isEnabled()
    box(dlg, "r1_permissive").setChecked(True)
    assert dlg.draft.profile.r1_permissive
    assert dlg.editors["r1_max_p"].isEnabled()
    assert spin(dlg, "r1_max_p").value() == 100
    spin(dlg, "r1_max_p").setValue(1000)
    assert dlg.draft.profile.r1_max_p == pytest.approx(1 / 1000)
    assert checked(dlg) == []
    dlg.profile_buttons["standard"].click()
    assert not dlg.draft.profile.r1_permissive


def test_groups_fees_and_network(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    box = dlg.group_boxes[FounderClass.P2P_TRACE]
    box.setCurrentIndex(box.findData(int(Group.UNTRACED)))
    assert dlg.draft.settings.group_overrides == {
        FounderClass.P2P_TRACE: Group.UNTRACED
    }
    assert dlg.is_marked("group:P2P-trace")
    assert dlg.long_term.text().startswith("de serie (10)")
    dlg.long_term.setValue(4.5)
    dlg.remix_fee.setValue(300)
    dlg.wasabi_port.setValue(37130)
    dlg.coordinator.setText("kruw")
    dlg.coordinator.editingFinished.emit()
    s = dlg.draft.settings
    assert (s.long_term_feerate, s.remix_fee_per_round) == (4.5, 300)
    assert dlg.draft.app == AppSettings(37130, "kruw")
    dlg.long_term.setValue(dlg.long_term.minimum())
    assert dlg.draft.settings.long_term_feerate is None
    # A wallet file has no sync to set.
    assert dlg.draft.stop_gap is None


def test_the_model_is_read_only(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    table = dlg.model_table
    assert table.rowCount() == 15  # REV is shown, not editable
    first = table.item(0, 0)
    assert first is not None and first.text() == "Sensibilidad de KYC"
    assert table.editTriggers() == table.EditTrigger.NoEditTriggers


def patched(monkeypatch: pytest.MonkeyPatch, accept: bool, change: str) -> None:
    """Make the dialog press a button and close with OK or Cancel."""

    def exec_(self: SettingsDialog) -> int:
        self.pick(change)
        return 1 if accept else 0

    monkeypatch.setattr(settings_module.SettingsDialog, "exec", exec_)


def test_the_demo_applies_on_ok_and_cancel_changes_nothing(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    win = DemoWindow(open_source(None)[:1], "es")
    qtbot.addWidget(win)
    patched(monkeypatch, accept=False, change="economy")
    win.settings_action.trigger()
    assert win.session.wallet_file.active == BUILTIN_PROFILES["standard"]
    patched(monkeypatch, accept=True, change="economy")
    win.settings_action.trigger()
    assert win.session.wallet_file.active == BUILTIN_PROFILES["economy"]
    assert "Se guardan al exportar" in win.status.text()
    assert win.windowTitle().endswith("(editada)")
    win.undo()
    assert win.session.wallet_file.active == BUILTIN_PROFILES["standard"]
    patched(monkeypatch, accept=True, change="standard")
    win.settings_action.trigger()
    assert win.status.text() == "Los ajustes no han cambiado."


def test_the_wallet_saves_only_after_confirming(
    qtbot: QtBot,
    data_dir: Path,  # noqa: F811
) -> None:
    win = WalletWindow(RealWallet(data_dir, "es", PASSWORD))
    qtbot.addWidget(win)
    before = draft(win.session)
    assert before.stop_gap == 200
    after = before.pick("economy").set_stop_gap(500).change("r1_permissive", True)
    asked: list[str] = []

    def no(text: str) -> bool:
        asked.append(text)
        return False

    win.confirm = no  # type: ignore[method-assign]
    assert not win.save_settings(before, after)
    assert "Perfil de partida: antes Por defecto, ahora Ahorro" in asked[0]
    assert "el origen KYC no se borra nunca" in asked[0]
    with Store.open_dir(data_dir, PASSWORD) as store:
        assert store.active_profile() == BUILTIN_PROFILES["standard"]
    win.confirm = lambda text: True  # type: ignore[method-assign]
    assert win.save_settings(before, after)
    assert win.status.text() == "Ajustes guardados."
    with Store.open_dir(data_dir, PASSWORD) as store:
        assert store.active_profile() == after.profile
        config = load_config(store)
        assert config is not None and config.stop_gap == 500
    assert draft(win.session) == after


def test_the_exclusion_calls_use_the_saved_port(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = Path(__file__).parents[2] / "examples" / "cartera-variada.yaml"
    win = DemoWindow(open_source(path), "es")
    qtbot.addWidget(win)
    assert all(":37128/" in c for c in win.exclusion_panel.calls())

    def exec_(self: SettingsDialog) -> int:
        self.wasabi_port.setValue(37130)
        return 1

    monkeypatch.setattr(settings_module.SettingsDialog, "exec", exec_)
    win.settings_action.trigger()
    calls = win.exclusion_panel.calls()
    assert calls and all(":37130/" in c for c in calls)


def test_every_tab_follows_the_active_profile(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scenario_loader import SCENARIO_DIR

    from thegreycow.gui.session import ACTIVE, open_file

    win = DemoWindow([open_file(SCENARIO_DIR / "E22.yaml")], "es")
    qtbot.addWidget(win)
    assert win.strip.title.text().startswith("Por defecto,")
    win.select_coins(["m1"])
    assert win.report is not None and win.report.verdict.name == "BLOCK"
    rows = {row.coin: row.rounds_left for row in win.model.rows}
    assert rows["m1"] == 3

    patched(monkeypatch, accept=True, change="economy")
    win.settings_action.trigger()
    assert win.strip.title.text().startswith("Ahorro,")
    assert {row.coin: row.rounds_left for row in win.model.rows}["m1"] == 0
    win.select_coins(["m1"])
    assert win.report is not None and win.report.verdict.name == "PERMIT"
    assert win.genome_view.toPlainText() == "\n".join(
        win.session.genome_text("m1", ACTIVE)
    )
    win.amount.setValue(50_000)
    win.search.click()
    assert win.selection == win.session.select(50_000, win.feerate.value(), ACTIVE)
    assert any("m1" in p.coins for p in win.selection.proposals)

    patched(monkeypatch, accept=True, change="strict")
    win.settings_action.trigger()
    win.select_coins(["m1"])
    assert win.report is not None and win.report.verdict.name == "BLOCK"

    before = draft(win.session)
    win.save_settings(before, before.change("a_min", 30))
    assert win.strip.title.text().startswith("Máxima privacidad, con cambios,")


def test_the_wallet_recomputes_without_syncing(
    qtbot: QtBot,
    data_dir: Path,  # noqa: F811
) -> None:
    def no_sync(path: Path) -> object:
        raise AssertionError("no sync")

    win = WalletWindow(RealWallet(data_dir, "es", PASSWORD), syncer=no_sync)  # type: ignore[arg-type]
    qtbot.addWidget(win)
    win.confirm = lambda text: True  # type: ignore[method-assign]
    before = draft(win.session)
    assert win.save_settings(before, before.pick("economy"))
    assert win.strip.title.text().startswith("Ahorro,")
    assert win.session.wallet_file.active == BUILTIN_PROFILES["economy"]


def combo(dlg: SettingsDialog, field: str) -> QComboBox:
    return cast(QComboBox, dlg.editors[field])


def test_the_mixing_tab_follows_the_buttons(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    assert combo(dlg, "mix_untraced").currentData() == "free"
    assert combo(dlg, "mix_trail_untraced").currentData() == "block"
    dlg.profile_buttons["strict"].click()
    assert combo(dlg, "mix_untraced").currentData() == "cost"
    dlg.profile_buttons["economy"].click()
    assert combo(dlg, "mix_trail_untraced").currentData() == "free"
    box_ = combo(dlg, "mix_trail_untraced")
    box_.setCurrentIndex(box_.findData("block"))
    assert checked(dlg) == []
    assert dlg.is_marked("mix_trail_untraced")
    assert "En el perfil: Libre" in dlg.labels["mix_trail_untraced"].toolTip()
    assert dlg.reset_button.isEnabled()
    dlg.reset_button.click()
    assert checked(dlg) == ["economy"]
    assert combo(dlg, "mix_trail_untraced").currentData() == "free"


def test_the_sisters_row_follows_the_buttons(qtbot: QtBot) -> None:
    dlg = dialog(qtbot)
    assert combo(dlg, "sisters").currentData() == "warn"
    assert combo(dlg, "sisters").currentText() == "Aviso fuerte"
    dlg.profile_buttons["strict"].click()
    assert combo(dlg, "sisters").currentData() == "block"
    dlg.profile_buttons["standard"].click()
    box_ = combo(dlg, "sisters")
    box_.setCurrentIndex(box_.findData("block"))
    assert checked(dlg) == []
    assert dlg.is_marked("sisters")
    assert "En el perfil: Aviso fuerte" in dlg.labels["sisters"].toolTip()
    assert dlg.draft.profile.sisters.value == "block"
    dlg.reset_button.click()
    assert checked(dlg) == ["standard"]
    assert combo(dlg, "sisters").currentData() == "warn"


def test_the_wallet_warns_when_the_table_opens_trail_with_cash(
    qtbot: QtBot,
    data_dir: Path,  # noqa: F811
) -> None:
    win = WalletWindow(RealWallet(data_dir, "es", PASSWORD))
    qtbot.addWidget(win)
    before = draft(win.session)
    asked: list[str] = []

    def no(text: str) -> bool:
        asked.append(text)
        return False

    win.confirm = no  # type: ignore[method-assign]
    win.save_settings(before, before.pick("strict"))
    win.save_settings(before, before.pick("economy"))
    win.save_settings(before, before.change("mix_trail_untraced", "cost"))
    assert "el efectivo queda atado" not in asked[0]
    assert "el efectivo queda atado" in asked[1]
    assert (
        "Rastro financiero con sin rastro: antes Bloqueo, ahora Con coste" in asked[2]
    )
    assert "el efectivo queda atado" in asked[2]


def test_the_demo_says_the_warning_when_it_applies(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    win = DemoWindow(open_source(None)[:1], "es")
    qtbot.addWidget(win)
    patched(monkeypatch, accept=True, change="economy")
    win.settings_action.trigger()
    assert "el efectivo queda atado" in win.status.text()
    patched(monkeypatch, accept=True, change="strict")
    win.settings_action.trigger()
    assert "el efectivo queda atado" not in win.status.text()


def test_the_wait_of_a_lone_coin_per_profile(qtbot: QtBot) -> None:
    """Default waits a week, Maximum privacy an hour, Economy until another
    coin comes."""
    dlg = dialog(qtbot)
    wait = cast(QSpinBox, dlg.editors["solo_wait_blocks"])
    assert wait.value() == 1_008
    dlg.profile_buttons["strict"].click()
    assert wait.value() == 6
    dlg.profile_buttons["economy"].click()
    assert wait.value() == wait.minimum()
    assert wait.text() == "hasta que llegue otra"
    assert checked(dlg) == ["economy"]
    wait.setValue(144)
    assert checked(dlg) == []
    assert dlg.is_marked("solo_wait_blocks")
    wait.setValue(wait.minimum())
    assert checked(dlg) == ["economy"]


def test_the_proxy_and_the_permission_are_saved(
    qtbot: QtBot,
    data_dir: Path,  # noqa: F811
) -> None:
    """Plan v1.0, step 6: the settings window changes how the chain is
    reached; the permission only shows for an Electrum directory."""
    win = WalletWindow(RealWallet(data_dir, "es", PASSWORD))
    qtbot.addWidget(win)
    before = draft(win.session)
    assert (before.proxy, before.clearnet) == ("auto", False)
    dlg = SettingsDialog(before, "es")
    qtbot.addWidget(dlg)
    dlg.proxy.setText("tor")
    dlg.proxy.editingFinished.emit()
    assert "Proxy 'tor' no válido" in dlg.error.text()
    assert dlg.draft.proxy == "auto"
    dlg.proxy.setText("127.0.0.1:9150")
    dlg.proxy.editingFinished.emit()
    dlg.clearnet.setChecked(True)
    after = dlg.draft
    assert (after.proxy, after.clearnet) == ("127.0.0.1:9150", True)
    win.confirm = lambda text: True  # type: ignore[method-assign]
    assert win.save_settings(before, after)
    with Store.open_dir(data_dir, PASSWORD) as store:
        config = load_config(store)
    assert config is not None
    assert (config.proxy, config.clearnet) == ("127.0.0.1:9150", True)


def test_a_wallet_file_has_no_proxy(qtbot: QtBot) -> None:
    d = dialog(qtbot).draft
    assert d.proxy is None and d.clearnet is None
    with pytest.raises(ValueError, match="data directory"):
        d.set_network(proxy="auto", clearnet=False)
