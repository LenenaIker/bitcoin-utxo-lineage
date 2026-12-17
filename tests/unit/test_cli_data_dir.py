"""tgc on a data directory, without network: init, label, eval, genome."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import bdkpython as bdk
import pytest
from scenario_loader import load_scenario

from thegreycow import datadir
from thegreycow.cli import EXIT_ERROR, EXIT_OK, main
from thegreycow.core.model.detect import ChainInput, ChainOutput, ChainTx
from thegreycow.store import Store
from thegreycow.sync import apply_chain, load_config

Capture = pytest.CaptureFixture[str]
ROOT = Path(__file__).parent.parent


def descriptors() -> tuple[str, str]:
    secret = bdk.DescriptorSecretKey(
        bdk.NetworkKind.TEST, bdk.Mnemonic(bdk.WordCount.WORDS12), None
    )
    desc = bdk.Descriptor.new_bip84(
        secret, bdk.KeychainKind.EXTERNAL, bdk.NetworkKind.TEST
    )
    public = str(desc).split("#")[0].replace("/0/*", "/<0;1>/*")
    return public, desc.to_string_with_secret()


def init(path: Path, capsys: Capture) -> int:
    public, _ = descriptors()
    code = main(
        [
            "init",
            str(path),
            "--descriptor",
            public,
            "--network",
            "regtest",
            "--electrum",
            "tcp://127.0.0.1:1",
        ]
    )
    capsys.readouterr()
    return code


@pytest.fixture
def data_dir(tmp_path: Path, capsys: Capture) -> Path:
    """A data directory with two deposits and a payment, as a sync leaves it."""
    path = tmp_path / "data"
    assert init(path, capsys) == EXIT_OK
    chain = [
        ChainTx("aa", (ChainInput("x", 0),), (ChainOutput(0, 300_000, True),), 10),
        ChainTx(
            "bb",
            (ChainInput("y", 0),),
            (ChainOutput(0, 9, False), ChainOutput(1, 200_000, True)),
            11,
        ),
    ]
    with Store.open_dir(path) as store:
        apply_chain(store, chain, 20)
    return path


def test_init_creates_only_the_encrypted_store(tmp_path: Path, capsys: Capture) -> None:
    path = tmp_path / "data"
    assert init(path, capsys) == EXIT_OK
    assert [p.name for p in path.iterdir()] == ["tgc.sqlite"]
    assert not datadir.is_plain(path)
    assert init(path, capsys) == EXIT_ERROR


def test_init_refuses_a_private_descriptor(tmp_path: Path, capsys: Capture) -> None:
    _, private = descriptors()
    code = main(
        ["init", str(tmp_path), "--descriptor", private, "--electrum", "tcp://x:1"]
    )
    assert code == EXIT_ERROR
    err = capsys.readouterr().err
    assert "clave privada" in err
    assert "prv" not in err  # the key is never echoed


def test_commands_need_an_initialized_directory(
    tmp_path: Path, capsys: Capture
) -> None:
    assert main(["sync", str(tmp_path)]) == EXIT_ERROR
    assert "tgc init" in capsys.readouterr().err


def test_label_and_unlabelled_coins(data_dir: Path, capsys: Capture) -> None:
    assert main(["eval", str(data_dir), "--coins", "aa:0", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["rules"] == ["R0"]
    assert main(["label", str(data_dir), "aa:0", "KYC:Kraken"]) == EXIT_OK
    assert "aa:0: origen KYC:Kraken" in capsys.readouterr().out
    assert main(["label", str(data_dir), "bb", "F2F-anon", "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["label"] == "tgc:F2F-anon"
    # Relabelling replaces the tag and keeps the user's own text.
    with Store.open_dir(data_dir) as store:
        store.upsert_label({"type": "tx", "ref": "bb", "label": "from Ana tgc:MIN"})
    main(["label", str(data_dir), "bb", "F2F-known"])
    with Store.open_dir(data_dir) as store:
        labels = store.labels()
    assert labels is not None
    assert labels.find("tx", "bb") == {
        "type": "tx",
        "ref": "bb",
        "label": "from Ana tgc:F2F-known",
    }
    capsys.readouterr()
    assert main(["eval", str(data_dir), "--coins", "aa:0", "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["verdict"] == "permit"
    assert main(["genome", str(data_dir), "bb:1"]) == EXIT_OK
    assert "F2F-known" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("ref", "tag", "error"),
    [("aa:0", "BANK", "Clase desconocida"), ("zz", "KYC", "no es un depósito")],
)
def test_bad_labels(
    data_dir: Path, capsys: Capture, ref: str, tag: str, error: str
) -> None:
    assert main(["label", str(data_dir), ref, tag]) == EXIT_ERROR
    assert error in capsys.readouterr().err


def test_labels_import_is_stored_in_a_data_dir(
    data_dir: Path, tmp_path: Path, capsys: Capture
) -> None:
    jsonl = tmp_path / "in.jsonl"
    jsonl.write_text('{"type": "output", "ref": "aa:0", "label": "tgc:ID"}\n')
    assert main(["labels", "import", str(data_dir), str(jsonl)]) == EXIT_OK
    capsys.readouterr()
    assert main(["genome", str(data_dir), "aa:0", "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["group"] == "identified"


def test_eval_uses_the_synced_tip(data_dir: Path, capsys: Capture) -> None:
    # A wallet file still works next to data directories.
    sc = load_scenario(ROOT / "scenarios" / "E01.yaml")
    assert sc.wallet_file.wallet.tip_height is None
    with Store.open_dir(data_dir) as store:
        assert store.load_wallet().tip_height == 20


def test_coinjoin_list_without_candidates(data_dir: Path, capsys: Capture) -> None:
    assert main(["coinjoin", "list", str(data_dir)]) == EXIT_OK
    assert "No hay transacciones" in capsys.readouterr().out
    assert main(["coinjoin", "confirm", str(data_dir), "aa"]) == EXIT_ERROR


def test_send_says_how_many_rounds_an_r3_coin_needs(
    data_dir: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from thegreycow import cli
    from thegreycow.core.select import Selection

    excluded = {"aa:0": frozenset({"R3"}), "bb:1": frozenset({"R1"})}
    selection = Selection((), excluded=excluded, rounds_left={"aa:0": 2})
    monkeypatch.setattr(cli.spend, "select_coins", lambda *a, **k: selection)
    args = ["send", str(data_dir), "--to", "bcrt1q" + "q" * 38]
    args += ["--amount", "50000", "--feerate", "2"]
    assert main(args) != EXIT_OK
    out = capsys.readouterr().out
    assert "aa:0 (R3). Rondas que le faltan para madurar: 2." in out
    assert "Fuera de la selección: bb:1 (R1).\n" in out
    assert main([*args, "--json"]) != EXIT_OK
    assert json.loads(capsys.readouterr().out)["rounds_left"] == {"aa:0": 2}


@pytest.fixture
def pending_dir(tmp_path: Path, capsys: Capture) -> Path:
    """A deposit mixed in a round the user has not confirmed yet."""
    path = tmp_path / "data"
    assert init(path, capsys) == EXIT_OK
    den = 5_000_000
    chain = [
        ChainTx("dd", (ChainInput("x", 0),), (ChainOutput(0, 6_000_000, True),), 10),
        ChainTx(
            "cj",
            (ChainInput("dd", 0), ChainInput("f1", 0), ChainInput("f2", 0)),
            (
                ChainOutput(0, den, True),
                ChainOutput(1, den, False),
                ChainOutput(2, den, False),
                ChainOutput(3, 990_000, True),
            ),
            11,
        ),
    ]
    with Store.open_dir(path) as store:
        apply_chain(store, chain, 20)
    assert main(["label", str(path), "dd", "KYC:Kraken"]) == EXIT_OK
    capsys.readouterr()
    return path


def test_eval_and_send_note_an_unconfirmed_candidate(
    pending_dir: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from thegreycow import cli
    from thegreycow.core.select import Selection

    # No proposal, so send builds no PSBT (there is no chain behind this test).
    excluded = {"cj:0": frozenset({"R3"}), "cj:3": frozenset({"R2"})}
    selection = Selection((), excluded=excluded)
    monkeypatch.setattr(cli.spend, "select_coins", lambda *a, **k: selection)
    note = "Nota: cj tiene forma de coinjoin y está sin confirmar"
    order = f"tgc coinjoin confirm {pending_dir} cj"
    main(["eval", str(pending_dir), "--coins", "cj:0"])
    out = capsys.readouterr().out
    assert note in out and "descienden: cj:0." in out and order in out
    main(["eval", str(pending_dir), "--coins", "cj:0", "--json"])
    assert json.loads(capsys.readouterr().out)["pending_candidates"] == {"cj": ["cj:0"]}
    args = ["send", str(pending_dir), "--to", "bcrt1q" + "q" * 38]
    args += ["--amount", "50000", "--feerate", "2", "--json"]
    main(args)
    pending = json.loads(capsys.readouterr().out)["pending_candidates"]
    assert pending == {"cj": ["cj:0", "cj:3"]}

    assert main(["coinjoin", "confirm", str(pending_dir), "cj"]) == EXIT_OK
    capsys.readouterr()
    main(["eval", str(pending_dir), "--coins", "cj:0"])
    assert note not in capsys.readouterr().out
    main(args)
    assert json.loads(capsys.readouterr().out)["pending_candidates"] == {}


def test_send_max_builds_without_change(
    data_dir: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from thegreycow import datadir

    for ref in ("aa:0", "bb:1"):
        main(["label", str(data_dir), ref, "F2F-anon"])
    calls: list[tuple[object, ...]] = []

    def fake_build(
        source: object, coins: object, to: object, amount: object, fees: object
    ) -> object:
        calls.append((coins, to, amount, fees))
        psbt = SimpleNamespace(serialize=lambda: "cHNidP8=")
        return SimpleNamespace(psbt=psbt, txid="ab" * 32)

    monkeypatch.setattr(datadir, "build", fake_build)
    capsys.readouterr()
    to = "bcrt1q" + "q" * 38
    args = ["send", str(data_dir), "--to", to, "--max", "--feerate", "2", "--json"]
    assert main(args) == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    ((coins, dest, amount, fees),) = calls
    chosen = data["no_serious"]
    assert list(coins) == chosen["coins"] and dest == to  # type: ignore[call-overload]
    assert amount == chosen["amount"] == chosen["gross"] - chosen["fee"]
    assert fees.change == 0 and fees.fee == chosen["fee"]  # type: ignore[attr-defined]
    # --amount and --max cannot go together.
    with pytest.raises(SystemExit):
        main(
            [
                "send",
                str(data_dir),
                "--to",
                to,
                "--max",
                "--amount",
                "5",
                "--feerate",
                "2",
            ]
        )


def test_send_exclude_leaves_coins_out(
    data_dir: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from thegreycow import datadir

    for ref in ("aa:0", "bb:1"):
        main(["label", str(data_dir), ref, "F2F-anon"])

    def fake_build(*_: object) -> object:
        psbt = SimpleNamespace(serialize=lambda: "cHNidP8=")
        return SimpleNamespace(psbt=psbt, txid="ab" * 32)

    monkeypatch.setattr(datadir, "build", fake_build)
    to = "bcrt1q" + "q" * 38
    base = ["send", str(data_dir), "--to", to, "--feerate", "2"]
    capsys.readouterr()
    args = [*base, "--amount", "100000", "--exclude", "aa:0", "--json"]
    assert main(args) == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["left_out"] == ["aa:0"]
    assert data["proposals"]
    assert all("aa:0" not in p["coins"] for p in data["proposals"])
    assert main([*base, "--amount", "100000", "--exclude", "aa:0"]) == EXIT_OK
    assert "Sin usar por elección tuya: aa:0." in capsys.readouterr().out
    # Leaving out every coin that pays: no option, and it says why.
    args = [*base, "--amount", "250000", "--exclude", "aa:0"]
    assert main(args) != EXIT_OK
    assert "Sin usar por elección tuya: aa:0." in capsys.readouterr().out
    args = [*base, "--max", "--exclude", "aa:0", "--json"]
    assert main(args) == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["no_serious"]["coins"] == ["bb:1"]
    assert main([*base, "--max", "--exclude", "aa:0"]) == EXIT_OK
    assert "Sin usar por elección tuya: aa:0." in capsys.readouterr().out
    assert main([*base, "--amount", "1000", "--exclude", "zz:9"]) == EXIT_ERROR
    assert "zz:9: no es una moneda gastable" in capsys.readouterr().err


def test_label_lists_and_accepts_suggestions(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Step 9: H1 (a deposit to two own addresses, one labelled) and H2 (a
    provider named in the user's own label), listed and then accepted."""
    from thegreycow import cli

    path = tmp_path / "data"
    assert init(path, capsys) == EXIT_OK
    chain = [
        ChainTx(
            "aa",
            (ChainInput("x", 0),),
            (ChainOutput(0, 300_000, True), ChainOutput(1, 200_000, True)),
            10,
        ),
        ChainTx("bb", (ChainInput("y", 0),), (ChainOutput(0, 90_000, True),), 11),
    ]

    def fake_sync(store: Store, *_: object) -> object:
        return apply_chain(store, chain, 20)

    monkeypatch.setattr(cli.setup, "sync", fake_sync)
    assert main(["sync", str(path)]) == EXIT_OK
    assert "sugerencias" not in capsys.readouterr().out
    assert main(["label", str(path)]) == EXIT_OK
    assert "No hay sugerencias" in capsys.readouterr().out

    with Store.open_dir(path) as store:
        store.upsert_label({"type": "tx", "ref": "bb", "label": "compra en Bisq"})
    assert main(["label", str(path), "aa:0", "KYC:Kraken"]) == EXIT_OK
    assert main(["sync", str(path)]) == EXIT_OK
    out = capsys.readouterr().out
    assert f"Hay sugerencias para 2 de ellos: tgc label {path}" in out

    assert main(["label", str(path)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Sugerencias para aa:1:\n  1. KYC:Kraken (H1): aa:1 viene de" in out
    assert "Sugerencias para bb:0:\n  1. P2P-trace:Bisq (H2)" in out
    assert main(["label", str(path), "bb", "--json"]) == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert [s["tag"] for s in data["bb"]] == ["P2P-trace:Bisq"]
    assert data["bb"][0]["source"] == "compra en Bisq"

    assert main(["label", str(path), "aa:1", "--accept"]) == EXIT_OK
    assert "aa:1: origen KYC:Kraken" in capsys.readouterr().out
    assert main(["label", str(path), "bb", "--accept", "1", "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["label"] == (
        "compra en Bisq tgc:P2P-trace:Bisq"
    )
    assert main(["label", str(path), "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {}
    assert main(["sync", str(path), "--json"]) == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["unlabelled"] == [] and data["suggested"] == []


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (["aa:0", "--accept"], "No hay sugerencias para aa:0"),
        (["aa:0", "KYC", "--accept"], "no las dos"),
        (["--accept"], "no las dos"),
        (["zz:0", "--accept"], "no es un depósito"),
    ],
)
def test_accept_errors(
    data_dir: Path, capsys: Capture, args: list[str], error: str
) -> None:
    assert main(["label", str(data_dir), *args]) == EXIT_ERROR
    assert error in capsys.readouterr().err


def test_accept_a_number_out_of_range(data_dir: Path, capsys: Capture) -> None:
    with Store.open_dir(data_dir) as store:
        store.upsert_label({"type": "output", "ref": "aa:0", "label": "Kraken"})
    assert main(["label", str(data_dir), "aa:0", "--accept", "2"]) == EXIT_ERROR
    assert "no tiene la sugerencia 2 (tiene 1)" in capsys.readouterr().err


def test_labels_imported_before_the_sync_are_kept(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In a data directory the label of a coin not synced yet is kept and
    applies on the next sync, so the message says so instead of "ignored"."""
    from thegreycow import cli

    path = tmp_path / "data"
    assert init(path, capsys) == EXIT_OK
    jsonl = tmp_path / "in.jsonl"
    jsonl.write_text('{"type": "tx", "ref": "aa", "label": "tgc:KYC:Kraken"}\n')
    assert main(["labels", "import", str(path), str(jsonl)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "aa aún no está en la cartera: su etiqueta queda guardada" in out
    assert "se ignora" not in out
    assert main(["labels", "import", str(path), str(jsonl), "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["kept_until_sync"] == ["aa"]
    chain = [ChainTx("aa", (ChainInput("x", 0),), (ChainOutput(0, 300_000, True),), 10)]

    def fake_sync(store: Store, *_: object) -> object:
        return apply_chain(store, chain, 20)

    monkeypatch.setattr(cli.setup, "sync", fake_sync)
    assert main(["sync", str(path), "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["unlabelled"] == []


def test_a_wallet_file_still_ignores_unknown_refs(
    tmp_path: Path, capsys: Capture
) -> None:
    """A wallet file keeps nothing, so there the tag is ignored."""
    wallet = ROOT.parent / "examples" / "cartera-variada.yaml"
    jsonl = tmp_path / "in.jsonl"
    jsonl.write_text('{"type": "tx", "ref": "zz", "label": "tgc:KYC"}\n')
    assert main(["labels", "import", str(wallet), str(jsonl)]) == EXIT_OK
    assert "zz no está en la cartera: su marca se ignora" in capsys.readouterr().out


def regtest_account_xpub(path: str) -> tuple[str, str]:
    """A new seed's fingerprint and account xpub at ``path``, as Wasabi shows them."""
    secret = bdk.DescriptorSecretKey(
        bdk.NetworkKind.TEST, bdk.Mnemonic(bdk.WordCount.WORDS12), None
    )
    public = str(secret.derive(bdk.DerivationPath(f"m/{path}")).as_public())
    fingerprint = public[1:9]
    return fingerprint, public.split("]")[1].split("/")[0]


def test_init_from_fingerprint_and_xpubs(tmp_path: Path, capsys: Capture) -> None:
    fp, xpub = regtest_account_xpub("84h/0h/0h")
    args = ["init", str(tmp_path / "d"), "--fingerprint", fp, "--xpub"]
    tail = ["--wallet", "wasabi", "--network", "regtest", "--electrum", "tcp://x:1"]
    assert main([*args, f"segwit:{xpub}", *tail]) == EXIT_OK
    out = capsys.readouterr().out
    assert f"wpkh([{fp}/84'/0'/0']{xpub}/<0;1>/*)#" in out
    with Store.open_dir(tmp_path / "d") as store:
        config = load_config(store)
    assert config is not None and config.descriptors[0] in out


def test_init_with_a_path_by_hand(tmp_path: Path, capsys: Capture) -> None:
    fp, xpub = regtest_account_xpub("84h/5h/0h")
    code = main(
        [
            "init",
            str(tmp_path / "d"),
            "--json",
            "--fingerprint",
            fp,
            "--xpub",
            f"segwit:{xpub}",
            "--path",
            "segwit:m/84'/5'/0'",
            "--network",
            "regtest",
            "--electrum",
            "tcp://x:1",
        ]
    )
    assert code == EXIT_OK
    (desc,) = json.loads(capsys.readouterr().out)["composed"]
    assert f"[{fp}/84'/5'/0']" in desc


@pytest.mark.parametrize(
    ("extra", "error"),
    [
        (["--descriptor", "wpkh(x)"], "no las dos cosas"),
        (["--path", "segwit:84h/1h/0h"], "no tiene ninguna --xpub"),
        (["--xpub", "legacy:abc"], "TIPO segwit o taproot"),
        ([], "hija 1h, pero la ruta 86h/1h/0h"),  # the standard preset
    ],
)
def test_init_from_keys_refused(
    tmp_path: Path, capsys: Capture, extra: list[str], error: str
) -> None:
    fp, xpub = regtest_account_xpub("84h/0h/1h")
    code = main(
        [
            "init",
            str(tmp_path / "d"),
            "--fingerprint",
            fp,
            "--xpub",
            f"taproot:{xpub}",
            *extra,
            "--network",
            "regtest",
            "--electrum",
            "tcp://x:1",
        ]
    )
    assert code == EXIT_ERROR
    assert not (tmp_path / "d").exists() or not any((tmp_path / "d").iterdir())
    assert error in capsys.readouterr().err


def test_received_payjoin_sync_label_and_note(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from thegreycow import cli

    path = tmp_path / "data"
    assert init(path, capsys) == EXIT_OK
    chain = [
        ChainTx("aa", (ChainInput("x", 0),), (ChainOutput(0, 1_000_000, True),), 10),
        ChainTx(
            "pj",
            (ChainInput("aa", 0), ChainInput("y", 0), ChainInput("z", 0)),
            (ChainOutput(0, 1_499_000, True), ChainOutput(1, 300_000, False)),
            11,
        ),
    ]

    def fake_sync(store: Store, *_: object) -> object:
        return apply_chain(store, chain, 20)

    monkeypatch.setattr(cli.setup, "sync", fake_sync)
    assert main(["sync", str(path)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "pj es un payjoin recibido: trae 499.000 sats de quien pagó" in out
    assert "2 depósito(s) sin etiquetar" in out

    assert main(["label", str(path), "aa:0", "F2F-anon"]) == EXIT_OK
    capsys.readouterr()
    assert main(["label", str(path), "pj:payjoin", "KYC:BullBitcoin"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "pj:payjoin: origen KYC:BullBitcoin" in out
    assert "juntó tus monedas del grupo 0 con un pago del grupo 2" in out
    with Store.open_dir(path) as store:
        labels = store.labels()
        assert labels is not None
        record = labels.find("tx", "pj")
        assert record is not None and record["label"] == "tgc:KYC:BullBitcoin"

    assert main(["sync", str(path), "--json"]) == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["unlabelled"] == [] and data["warnings"] == []


def test_keys_can_come_from_the_standard_input(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The xpub stays out of the shell history; the password, with
    --password-stdin, is the line after it."""
    fp, xpub = regtest_account_xpub("84h/0h/0h")
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{xpub}\nsecret\n"))
    args = ["init", str(tmp_path / "d"), "--fingerprint", fp, "--xpub", "segwit:-"]
    tail = ["--network", "regtest", "--password-stdin"]
    assert main([*args, *tail]) == EXIT_OK
    assert xpub in capsys.readouterr().out
    with Store.open_dir(tmp_path / "d", "secret") as store:
        config = load_config(store)
    assert config is not None and xpub in config.descriptors[0]
    desc = config.descriptors[0]
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{desc}\n\n"))
    argv = ["init", str(tmp_path / "e"), "--descriptor", "-", "--network", "regtest"]
    assert main([*argv, "--password-stdin"]) == EXIT_OK
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main(["init", str(tmp_path / "f"), "--descriptor", "-"]) == EXIT_ERROR
    assert "entrada estándar" in capsys.readouterr().err
