"""The active profile of a wallet."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from test_cli import scenario_wallet
from test_cli_data_dir import data_dir  # noqa: F401  (fixture)

from thegreycow.cli import EXIT_BLOCKED, EXIT_ERROR, EXIT_OK, main
from thegreycow.core.privacy.params import (
    ECONOMY,
    STANDARD,
    STRICT,
    MixTreatment,
    SisterTreatment,
    adjust,
)
from thegreycow.store import Store
from thegreycow.wallet_file import dumps, load, parse, parse_active

Capture = pytest.CaptureFixture[str]
ROOT = Path(__file__).parent.parent


@pytest.fixture
def e15(tmp_path: Path) -> Path:
    return scenario_wallet("E15", tmp_path)


def verdict(wallet: Path, capsys: Capture, *extra: str) -> str:
    capsys.readouterr()
    main(["eval", str(wallet), "--coins", "small", "--json", *extra])
    return str(json.loads(capsys.readouterr().out)["verdict"])


def test_a_wallet_without_profile_key_uses_the_default_profile(e15: Path) -> None:
    assert load(e15).active == STANDARD
    assert "profile" not in yaml.safe_load(dumps(load(e15)))


def test_the_active_profile_round_trips_in_the_wallet_file(e15: Path) -> None:
    wf = load(e15)
    for active in (STRICT, ECONOMY, adjust(STANDARD, {"a_min": 10})):
        again = parse(yaml.safe_load(dumps(replace(wf, active=active))))
        assert again.active == active


def test_a_built_in_profile_is_written_by_name(e15: Path) -> None:
    data = yaml.safe_load(dumps(replace(load(e15), active=ECONOMY)))
    assert data["profile"] == "economy"
    changed = adjust(ECONOMY, {"max_inputs": 6})
    data = yaml.safe_load(dumps(replace(load(e15), active=changed)))
    assert data["profile"] == {"base": "economy", "max_inputs": 6}


@pytest.mark.parametrize(
    "raw",
    [
        {"base": "nope"},
        {"base": "standard", "a_min": 1},
        {"base": "standard", "name": "x"},
        {"base": "standard", "cooldown_severity": "loud"},
        "nope",
    ],
)
def test_a_bad_profile_key_is_refused(e15: Path, raw: object) -> None:
    data = yaml.safe_load(e15.read_text("utf-8"))
    data["profile"] = raw
    with pytest.raises(ValueError):
        parse(data)


def test_commands_use_the_active_profile_unless_told(
    e15: Path, capsys: Capture
) -> None:
    assert verdict(e15, capsys) == "block"
    assert main(["profile", str(e15), "--base", "economy"]) == EXIT_OK
    assert verdict(e15, capsys) == "permit"
    assert verdict(e15, capsys, "--profile", "standard") == "block"
    assert main(["profile", str(e15), "--set", "a_min=20"]) == EXIT_OK
    assert verdict(e15, capsys) == "block"
    assert main(["profile", str(e15), "--reset"]) == EXIT_OK
    assert verdict(e15, capsys) == "permit"


def test_profile_keeps_the_rest_of_the_wallet_file(e15: Path) -> None:
    before = yaml.safe_load(e15.read_text("utf-8"))
    main(["profile", str(e15), "--set", "a_min=10", "--set", "r1_max_p=1/1000"])
    after = yaml.safe_load(e15.read_text("utf-8"))
    assert after.pop("profile") == {"base": "standard", "a_min": 10, "r1_max_p": 0.001}
    assert after == before
    main(["profile", str(e15), "--reset"])
    assert yaml.safe_load(e15.read_text("utf-8")) == before


def test_profile_shows_the_changes(e15: Path, capsys: Capture) -> None:
    main(["profile", str(e15)])
    first, table = capsys.readouterr().out.strip().splitlines()
    assert first == "Perfil activo: Por defecto."
    assert "sin rastro libre, rastro con sin rastro bloqueo" in table
    main(["profile", str(e15), "--set", "a_min=10"])
    out = capsys.readouterr().out
    assert "Por defecto, con cambios:" in out
    assert "- a_min: 10 (de serie: 20)" in out
    main(["profile", str(e15), "--json", "--lang", "en"])
    data = json.loads(capsys.readouterr().out)
    assert data["base"] == "standard"
    assert data["selected"] is None
    assert data["changes"] == {"a_min": 10}
    assert data["values"]["max_inputs"] == 20
    assert data["values"]["mix_trail_untraced"] == "block"


def test_profile_sets_the_mixing_table(e15: Path, capsys: Capture) -> None:
    main(["profile", str(e15), "--set", "mix_untraced=cost"])
    out = capsys.readouterr().out
    assert "- mix_untraced: cost (de serie: free)" in out
    assert parse_active(yaml.safe_load(e15.read_text())["profile"]) == adjust(
        STANDARD, {"mix_untraced": MixTreatment.COST}
    )
    assert main(["profile", str(e15), "--set", "mix_untraced=nada"]) != 0
    assert "se admite free, cost, block" in capsys.readouterr().err


def test_profile_sets_the_sisters(e15: Path, capsys: Capture) -> None:
    main(["profile", str(e15), "--set", "sisters=block"])
    out = capsys.readouterr().out
    assert "- sisters: block (de serie: warn)" in out
    assert "Hermanas de coinjoin (R4 y R8): bloqueo." in out
    assert parse_active(yaml.safe_load(e15.read_text())["profile"]) == adjust(
        STANDARD, {"sisters": SisterTreatment.BLOCK}
    )
    assert main(["profile", str(e15), "--set", "sisters=free"]) != 0
    assert "se admite warn, block" in capsys.readouterr().err


@pytest.mark.parametrize(
    "item",
    ["a_min", "a_min=x", "a_min=1.5", "nope=1", "r1_permissive=maybe", "a_min=3"],
)
def test_profile_refuses_bad_changes(e15: Path, capsys: Capture, item: str) -> None:
    before = e15.read_text("utf-8")
    assert main(["profile", str(e15), "--set", item]) == EXIT_ERROR
    assert "Error" in capsys.readouterr().err
    assert e15.read_text("utf-8") == before


def test_profile_refuses_to_write_a_scenario_file(capsys: Capture) -> None:
    scenario = ROOT / "scenarios" / "E15.yaml"
    before = scenario.read_text("utf-8")
    assert main(["profile", str(scenario), "--base", "economy"]) == EXIT_ERROR
    assert "escenario" in capsys.readouterr().err
    assert scenario.read_text("utf-8") == before
    assert main(["profile", str(scenario)]) == EXIT_OK


def test_the_active_profile_is_stored_in_a_data_dir(
    data_dir: Path,  # noqa: F811
    capsys: Capture,
) -> None:
    with Store.open_dir(data_dir) as store:
        assert store.active_profile() == STANDARD
    assert (
        main(["profile", str(data_dir), "--base", "strict", "--set", "a_min=40"]) == 0
    )
    with Store.open_dir(data_dir) as store:
        assert store.active_profile() == adjust(STRICT, {"a_min": 40})
        assert store.load().active == adjust(STRICT, {"a_min": 40})


def test_the_anonset_cache_tells_profiles_with_the_same_name_apart(e15: Path) -> None:
    wf = load(e15)
    with Store(":memory:") as store:
        store.save_wallet(wf.wallet)
        mine = adjust(STANDARD, {"sybil_discount": 0.0})
        store.refresh_caches(wf.wallet, STANDARD)
        assert store.cached_anonsets(STANDARD) is not None
        assert store.cached_anonsets(mine) is None


def test_eval_exit_status_still_blocks(e15: Path) -> None:
    assert main(["eval", str(e15), "--coins", "small"]) == EXIT_BLOCKED


@pytest.mark.parametrize(
    ("base", "es", "en"),
    [
        ("economy", "Ahorro", "Economy"),
        ("strict", "Máxima privacidad", "Maximum privacy"),
    ],
)
def test_messages_name_the_profile_as_shown(base: str, es: str, en: str) -> None:
    from thegreycow.core.presentation.explain import message, profile_label

    assert profile_label(base, "es") == es
    assert profile_label(base, "en") == en
    line = message("cli_max_none", "es", profile=profile_label(base, "es"))
    assert line.endswith(f"con el perfil {es}.")
