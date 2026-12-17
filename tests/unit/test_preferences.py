"""The settings draft, without Qt."""

from __future__ import annotations

from pathlib import Path

import pytest

from thegreycow.core import BUILTIN_PROFILES, FounderClass, Group, Settings
from thegreycow.core.privacy.params import PREFERENCES, STANDARD, STRICT
from thegreycow.gui.preferences import (
    ADVANCED,
    MIX_TAB_FIELDS,
    R1_FIELDS,
    SHOWN,
    Draft,
    SettingError,
    change_lines,
    differences,
    model_values,
    profile_state,
    relaxes_r1,
)
from thegreycow.gui.session import draft, open_file, with_draft
from thegreycow.store import Store
from thegreycow.wallet_file import AppSettings, load, parse, save

WALLET = {
    "founders": [{"id": "F", "class": "F2F-anon"}],
    "transactions": [
        {"id": "d", "type": "receive", "outputs": [{"id": "u", "amount": 1000}]}
    ],
}


def start() -> Draft:
    return Draft(profile=STANDARD, settings=Settings(), app=AppSettings())


def test_every_preference_is_in_one_place_of_the_window() -> None:
    assert sorted((*SHOWN, *ADVANCED, *R1_FIELDS, *MIX_TAB_FIELDS)) == sorted(
        PREFERENCES
    )


def test_a_button_is_selected_only_without_changes() -> None:
    d = start()
    assert d.selected == "standard"
    changed = d.change("a_min", 10)
    assert changed.selected is None
    assert changed.changed == {"a_min"}
    assert changed.base_value("a_min") == 20
    back = changed.reset()
    assert back.selected == "standard"
    assert not back.changed


def test_pressing_a_button_takes_exactly_that_profile() -> None:
    d = start().change("a_min", 10).change("r1_permissive", True).pick("economy")
    assert d.profile == BUILTIN_PROFILES["economy"]
    assert d.selected == "economy"
    assert not d.profile.r1_permissive


def test_no_button_relaxes_r1() -> None:
    for name in BUILTIN_PROFILES:
        assert not start().pick(name).profile.r1_permissive


def test_reaching_another_builtin_by_hand_selects_it() -> None:
    d = start()
    for field in PREFERENCES:
        d = d.change(field, getattr(STRICT, field))
    assert d.selected == "strict"
    assert d.profile.base == "strict"
    assert not d.changed


def test_out_of_range_values_are_refused() -> None:
    with pytest.raises(SettingError) as err:
        start().change("a_min", 2)
    assert err.value.text("es") == (
        "Anonset mínimo para gastar tiene que estar entre 5 y 500."
    )
    with pytest.raises(SettingError):
        start().change("r1_max_p", 1 / 2)
    with pytest.raises(SettingError) as err:
        start().change("info_below_bits", 4.0)
    assert "3 bits" in err.value.text("es")
    with pytest.raises(SettingError):
        start().set_app(wasabi_port=0, coordinator=None)
    with pytest.raises(SettingError):
        start().set_fees(long_term_feerate=0.0, remix_fee_per_round=None)


def test_the_sync_gap_only_exists_in_a_data_directory() -> None:
    with pytest.raises(ValueError):
        start().set_stop_gap(300)
    d = Draft(STANDARD, Settings(), AppSettings(), stop_gap=200)
    assert d.set_stop_gap(300).stop_gap == 300
    with pytest.raises(SettingError):
        d.set_stop_gap(5)


def test_a_group_back_to_its_default_is_no_override() -> None:
    d = start().set_group(FounderClass.P2P_TRACE, Group.UNTRACED)
    assert d.settings.group_overrides == {FounderClass.P2P_TRACE: Group.UNTRACED}
    d = d.set_group(FounderClass.P2P_TRACE, Group.FINANCIAL_TRAIL)
    assert d.settings.group_overrides == {}


def test_the_confirmation_lists_each_change() -> None:
    before = start()
    after = (
        before.pick("economy")
        .change("r1_permissive", True)
        .set_group(FounderClass.P2P_TRACE, Group.UNTRACED)
        .set_fees(long_term_feerate=5.0, remix_fee_per_round=300)
        .set_app(wasabi_port=37130, coordinator=" kruw ")
    )
    assert after.app.coordinator == "kruw"
    lines = change_lines(before, after, "es")
    assert lines[0] == "Perfil de partida: antes Por defecto, ahora Ahorro"
    assert "Anonset mínimo para gastar: antes 20, ahora 5" in lines
    assert "Modo permisivo de R1: antes no, ahora sí" in lines
    assert "P2P-trace: antes rastro financiero, ahora sin rastro" in lines
    assert "Comisión a largo plazo (sat/vB): antes de serie (10), ahora 5" in lines
    assert "Puerto JSON-RPC de Wasabi: antes 37128, ahora 37130" in lines
    assert not differences(before, before)


def test_relaxing_r1_is_told_apart() -> None:
    d = start()
    on = d.change("r1_permissive", True)
    assert relaxes_r1(d, on)
    assert relaxes_r1(on, on.change("r1_max_p", 1 / 10))
    assert not relaxes_r1(on, on.change("r1_max_p", 1 / 1000))
    assert not relaxes_r1(on, d)
    assert not relaxes_r1(d, d.change("a_min", 10))


def test_profile_state() -> None:
    d = start()
    assert profile_state(d, "es") == "Perfil: Por defecto."
    assert profile_state(d.change("a_min", 10), "es") == (
        "Perfil: Por defecto, con 1 cambio."
    )
    two = d.change("a_min", 10).change("p_bit", 100)
    assert profile_state(two, "en") == "Profile: Default, with 2 changes."


def test_the_model_is_shown_whole() -> None:
    values = model_values()
    assert values["sens:KYC"] == 1.0
    assert values["pair_cross_group"] == 1.0
    assert values["link_bits"] == 10.0
    assert len([k for k in values if k.startswith("sens:")]) == len(FounderClass)


def test_a_session_keeps_the_draft_and_exports_it(tmp_path: Path) -> None:
    path = tmp_path / "w.yaml"
    save(parse(WALLET), path)
    session = open_file(path)
    d = (
        draft(session)
        .pick("economy")
        .change("a_min", 10)
        .set_group(FounderClass.F2F_ANON, Group.FINANCIAL_TRAIL)
        .set_app(wasabi_port=37130, coordinator="kruw")
    )
    edited = with_draft(session, d)
    assert draft(edited) == d
    out = tmp_path / "out.yaml"
    save(edited.wallet_file, out)
    wf = load(out)
    assert wf.active == d.profile
    assert wf.app == AppSettings(37130, "kruw")
    assert wf.wallet.settings.group_overrides == {
        FounderClass.F2F_ANON: Group.FINANCIAL_TRAIL
    }
    assert load(path).app == AppSettings()


def test_wallet_file_app_key() -> None:
    assert parse(WALLET).app == AppSettings()
    wf = parse({**WALLET, "app": {"wasabi_port": 37130}})
    assert wf.app.wasabi_port == 37130
    for bad in ({"wasabi_port": 0}, {"wasabi_port": "x"}, {"port": 1}):
        with pytest.raises(ValueError):
            parse({**WALLET, "app": bad})


def test_store_keeps_app_settings_and_settings(tmp_path: Path) -> None:
    with Store(tmp_path / "tgc.sqlite") as store:
        store.save_wallet(parse(WALLET).wallet)
        version = store.graph_version
        assert store.app_settings() == AppSettings()
        store.set_app_settings(AppSettings(37130, "kruw"))
        settings = Settings(
            group_overrides={FounderClass.F2F_ANON: Group.IDENTIFIED},
            remix_fee_per_round=300,
            long_term_feerate=5.0,
        )
        store.save_settings(settings)
        assert store.graph_version > version
        wf = store.load()
        assert wf.app == AppSettings(37130, "kruw")
        assert wf.wallet.settings == settings
        assert len(wf.wallet.transactions) == 1
        store.set_app_settings(AppSettings())
        assert store.get_meta("app") is None
