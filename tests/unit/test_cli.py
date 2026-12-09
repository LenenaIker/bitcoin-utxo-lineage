"""The tgc command on the fixtures of E3 and E6, and on every scenario case."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml
from scenario_loader import Case, CaseKind, load_all

from thegreycow import __version__
from thegreycow.cli import EXIT_BLOCKED, EXIT_ERROR, EXIT_OK, main
from thegreycow.examples import _expand
from thegreycow.gui import QT_MODULES

ROOT = Path(__file__).parent.parent
FIXTURES = ROOT / "fixtures"

Capture = pytest.CaptureFixture[str]
SCENARIOS = load_all()


def scenario_wallet(name: str, tmp_path: Path) -> Path:
    """The wallet part of a scenario, with its macros expanded."""
    data = yaml.safe_load((ROOT / "scenarios" / f"{name}.yaml").read_text("utf-8"))
    path = tmp_path / f"{name}.yaml"
    wallet = {k: data[k] for k in ("founders", "settings", "profiles") if k in data}
    wallet["transactions"] = _expand(data["transactions"])
    path.write_text(yaml.safe_dump(wallet), encoding="utf-8")
    return path


@pytest.fixture
def e3(tmp_path: Path) -> Path:
    return scenario_wallet("E03", tmp_path)


@pytest.fixture
def e6(tmp_path: Path) -> Path:
    return scenario_wallet("E06", tmp_path)


@pytest.fixture
def labelled(tmp_path: Path) -> Path:
    for name in ("labelled-wallet.yaml", "sparrow-labels.jsonl"):
        shutil.copy(FIXTURES / name, tmp_path / name)
    return tmp_path / "labelled-wallet.yaml"


def test_version(capsys: Capture) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out == f"tgc {__version__}\n"


def test_no_command_prints_help(capsys: Capture) -> None:
    assert main([]) == EXIT_OK
    assert "uso: tgc" in capsys.readouterr().out


# eval


def test_eval_e3_sisters(e3: Path, capsys: Capture) -> None:
    assert main(["eval", str(e3), "--coins", "m1,m2"]) == EXIT_OK
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "Veredicto: Aviso fuerte"
    assert "Coste: 2,27 bits" in out
    assert "salieron de la misma ronda" in out
    assert "de 35 a 7" in out


def test_eval_block_exits_with_one(e3: Path, capsys: Capture) -> None:
    code = main(
        ["eval", str(e3), "--coins", "m1,m2", "--profile", "strict", "--lang", "en"]
    )
    assert code == EXIT_BLOCKED
    out = capsys.readouterr().out
    assert out.startswith("Verdict: Block")
    assert "has not matured yet" in out


def test_eval_e6_json(e6: Path, capsys: Capture) -> None:
    assert main(["eval", str(e6), "--coins", "ch1,mb", "--json"]) == EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["verdict"] == "warning"
    assert report["rules"] == ["R5", "R7"]
    assert report["bits"] == pytest.approx(2.14, rel=0.01)
    assert report["bits_per_observer"]["recipient"] == report["bits"]
    assert {f["rule"] for f in report["findings"]} >= {"R5", "R7"}
    assert any("sabrá que esta otra moneda" in e for e in report["explanations"])


def test_eval_coinjoin(e3: Path, capsys: Capture) -> None:
    assert main(["eval", str(e3), "--coins", "m1,m2", "--coinjoin", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "permit"


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (["--coins", "zz"], "zz no es una moneda propia sin gastar"),
        (["--coins", "u1"], "u1 no es una moneda propia sin gastar"),
        (["--coins", "m1", "--profile", "x"], "Perfil desconocido: x"),
    ],
)
def test_eval_errors(e3: Path, capsys: Capture, args: list[str], error: str) -> None:
    assert main(["eval", str(e3), *args]) == EXIT_ERROR
    assert error in capsys.readouterr().err


def test_missing_or_bad_wallet_file(tmp_path: Path, capsys: Capture) -> None:
    assert main(["eval", str(tmp_path / "nope.yaml"), "--coins", "a"]) == EXIT_ERROR
    assert "Error:" in capsys.readouterr().err
    bad = tmp_path / "bad.yaml"
    bad.write_text("transactions: 3\n", encoding="utf-8")
    assert main(["genome", str(bad), "a"]) == EXIT_ERROR
    assert "transactions must be a list" in capsys.readouterr().err


# genome


def test_genome_e6_change(e6: Path, capsys: Capture) -> None:
    assert main(["genome", str(e6), "ch1"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Fundadores: FA (F2F-anon)" in out
    assert "Grupo: sin rastro" in out
    assert "cadena 140, destinatario 1\n" in out
    assert "Wasabi" not in out
    assert "Saltos ciegos: 2" in out


def test_genome_json(e3: Path, capsys: Capture) -> None:
    assert main(["genome", str(e3), "m1", "--json"]) == EXIT_OK
    gen = json.loads(capsys.readouterr().out)
    assert gen["coin"] == "m1"
    assert gen["founders"] == ["K1"]
    assert gen["group"] == "identified"
    assert gen["anonset"]["chain"] == pytest.approx(35.3, rel=0.01)
    assert gen["blind_hops"] == 1
    assert "wasabi_anonset" not in gen


def test_genome_of_a_spent_coin_is_allowed(e3: Path, capsys: Capture) -> None:
    assert main(["genome", str(e3), "u1"]) == EXIT_OK
    assert "Kraken (KYC)" in capsys.readouterr().out


# labels


def test_labels_import_reports_assignments(e3: Path, capsys: Capture) -> None:
    labels = FIXTURES / "sparrow-labels.jsonl"
    assert main(["labels", "import", str(e3), str(labels), "--json"]) == EXIT_OK
    result = json.loads(capsys.readouterr().out)
    # E3's d1 already has K1 (KYC, Kraken): the matching tag adds nothing.
    assert result["assigned"] == {}
    assert result["records"] == 8
    assert {w["kind"] for w in result["warnings"]} == {"unknown_ref", "tag_not_on_root"}


def test_labels_import_readable(
    labelled: Path, tmp_path: Path, capsys: Capture
) -> None:
    plain = tmp_path / "plain.yaml"
    text = labelled.read_text("utf-8").replace("labels: sparrow-labels.jsonl\n", "")
    plain.write_text(text, encoding="utf-8")
    labels = tmp_path / "sparrow-labels.jsonl"
    assert main(["labels", "import", str(plain), str(labels)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "u1: KYC:Kraken (fundador d1)" in out
    assert "v1: P2P-trace:Bisq (fundador d2)" in out
    assert "cj1:0 no es un depósito" in out


def test_labels_export_and_overwrite(
    labelled: Path, tmp_path: Path, capsys: Capture
) -> None:
    out_file = tmp_path / "out.jsonl"
    args = ["labels", "export", str(labelled), str(out_file), "--summary"]
    assert main(args) == EXIT_OK
    out = capsys.readouterr().out
    assert "Escritos 9 registros" in out
    assert "revela el genoma" in out
    lines = out_file.read_text("utf-8").splitlines()
    assert any("[tgc g2 A7 cj1]" in line for line in lines)

    assert main(args) == EXIT_ERROR
    assert "--force" in capsys.readouterr().err
    # Without --summary there is none (the app's default too), and the old
    # --no-summary still works.
    for flag in ([], ["--no-summary"]):
        args = ["labels", "export", str(labelled), str(out_file), "--force", *flag]
        assert main(args) == EXIT_OK
        assert "revela el genoma" not in capsys.readouterr().out
        assert "[tgc g" not in out_file.read_text("utf-8")
    args = ["labels", "export", str(labelled), str(out_file), "--force"]
    assert main([*args, "--summary", "--no-summary"]) == EXIT_ERROR


# Exit criterion 4 of the plan: any fixture, one sentence per warning.


@pytest.mark.parametrize(
    ("scenario", "case", "profile"),
    [
        (s.path.stem, c, p)
        for s in SCENARIOS
        for c in s.cases
        if c.kind is not CaseKind.GENOME
        for p in c.expected
    ],
    ids=lambda v: getattr(v, "name", v),
)
def test_every_scenario_case_through_the_cli(
    scenario: str, case: Case, profile: str, tmp_path: Path, capsys: Capture
) -> None:
    path = scenario_wallet(scenario, tmp_path)
    args = ["eval", str(path), "--coins", ",".join(case.coins), "--profile", profile]
    if case.kind is CaseKind.COINJOIN:
        args.append("--coinjoin")
    if case.height is not None:
        args += ["--height", str(case.height)]
    if case.destination is not None:
        args += ["--to", case.destination]
    code = main([*args, "--json"])
    report = json.loads(capsys.readouterr().out)
    assert code == (EXIT_BLOCKED if report["verdict"] == "block" else EXIT_OK)
    shown = {f["rule"] for f in report["findings"] if f["verdict"] != "permit"}
    assert len(report["explanations"]) >= len(shown)


def test_eval_defaults_to_the_synced_tip(tmp_path: Path, capsys: Capture) -> None:
    e16 = scenario_wallet("E16", tmp_path)
    data = yaml.safe_load(e16.read_text("utf-8"))
    data["tip_height"] = 1011
    e16.write_text(yaml.safe_dump(data), encoding="utf-8")
    args = ["eval", str(e16), "--coins", "m2", "--json"]
    main(args)
    at_tip = json.loads(capsys.readouterr().out)
    main([*args, "--height", "1200"])
    later = json.loads(capsys.readouterr().out)
    assert "R9" in {f["rule"] for f in at_tip["findings"]}
    assert "R9" not in {f["rule"] for f in later["findings"]}


def test_eval_reads_a_scenario_file_directly(capsys: Capture) -> None:
    path = ROOT / "scenarios" / "E05.yaml"
    assert main(["eval", str(path), "--coins", "m1,m2", "--json"]) == EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["verdict"] == "strong_warning" and report["rules"] == ["R8"]
    assert main(["genome", str(path), "m2"]) == EXIT_OK


def test_demo_without_qt_says_how_to_install_it(
    monkeypatch: pytest.MonkeyPatch, capsys: Capture
) -> None:
    import sys

    # Block Qt even when another test already imported it: a cached
    # submodule would otherwise import without its parent.
    for name in [m for m in sys.modules if m.split(".")[0] in QT_MODULES]:
        monkeypatch.setitem(sys.modules, name, None)
    for name in QT_MODULES:
        monkeypatch.setitem(sys.modules, name, None)
    for name in [m for m in sys.modules if m.startswith("thegreycow.gui.")]:
        monkeypatch.delitem(sys.modules, name)
    import thegreycow.gui

    monkeypatch.delattr(thegreycow.gui, "app", raising=False)
    assert main(["demo"]) == EXIT_ERROR
    assert "pip install 'thegreycow[gui]'" in capsys.readouterr().err


def test_demo_of_a_missing_file(tmp_path: Path, capsys: Capture) -> None:
    assert main(["demo", str(tmp_path / "nope.yaml")]) == EXIT_ERROR
    assert "no existe" in capsys.readouterr().err


def test_max_on_a_scenario(capsys: Capture) -> None:
    path = ROOT / "scenarios" / "E09.yaml"
    assert main(["max", str(path), "--feerate", "2"]) == EXIT_OK
    text = capsys.readouterr().out
    assert text.startswith("Saldo total: ")
    assert "\nMáximo sin bloqueo: " in text
    assert main(["max", str(path), "--feerate", "2", "--json"]) == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    best = data["no_block"]
    assert best["amount"] == best["gross"] - best["fee"]
    assert data["no_serious"]["amount"] <= best["amount"]
    assert data["no_warning"] is None or (
        data["no_warning"]["amount"] <= data["no_serious"]["amount"]
    )
    assert best["amount"] <= data["spendable"] <= data["total"]


def test_max_when_nothing_can_go(tmp_path: Path, capsys: Capture) -> None:
    wallet = tmp_path / "w.yaml"
    wallet.write_text(
        "transactions:\n"
        "  - {id: d1, type: receive, outputs: [{id: u1, amount: 100000}]}\n"
    )
    # An unlabelled deposit blocks alone (R0).
    assert main(["max", str(wallet), "--feerate", "2"]) == EXIT_BLOCKED
    assert "No se puede enviar nada sin bloqueo" in capsys.readouterr().out


def test_pockets_of_the_varied_example(capsys: Capture) -> None:
    path = ROOT.parent / "examples" / "cartera-variada.yaml"
    assert main(["pockets", str(path)]) == EXIT_OK
    text = capsys.readouterr().out
    assert text.startswith("Bolsillo 1 (sin rastro): ")
    assert "Aparte: d12:0 (R0)" in text
    assert main(["pockets", str(path), "--profile", "strict", "--json"]) == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert len(data["pockets"]) == 4
    apart = {a["coin"]: a for a in data["apart"]}
    assert apart["cj1:0"] == {
        "coin": "cj1:0",
        "rules": ["R3"],
        "rounds_left": 2,
        "waiting": False,
    }
    for pocket in data["pockets"]:
        assert pocket["verdict"] != "block"
        assert set(pocket["max"]["coins"]) <= set(pocket["coins"])


def test_exclusions_of_the_varied_example(capsys: Capture, tmp_path: Path) -> None:
    path = ROOT.parent / "examples" / "cartera-variada.yaml"
    assert main(["exclusions", str(path), "--rpc", "--wasabi-wallet", "w1"]) == EXIT_OK
    text = capsys.readouterr().out
    assert text.startswith("Esta ronda es para el grupo identificado")
    assert "Pueden entrar juntas: d3:0, cj1:1, p1:1." in text
    assert "http://127.0.0.1:37128/w1" in text
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["app"] = {"wasabi_port": 37130}
    ported = tmp_path / "ported.yaml"
    ported.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert main(["exclusions", str(ported), "--rpc", "--wasabi-wallet", "w1"]) == 0
    assert "http://127.0.0.1:37130/w1" in capsys.readouterr().out
    args = ["exclusions", str(ported), "--rpc", "--wasabi-port", "37200"]
    assert main(args) == EXIT_OK
    assert "http://127.0.0.1:37200/" in capsys.readouterr().out
    args = ["exclusions", str(path), "--group", "untraced", "--json"]
    assert main(args) == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["group"] == "untraced" and data["chosen"]
    assert len(data["rpc"]) == len(data["excluded"])
    for payload, item in zip(data["rpc"], data["excluded"], strict=True):
        assert payload["params"] == [item["txid"], item["n"], True]
