"""``tgc reveal`` on a data directory, without network."""

from __future__ import annotations

import json
from pathlib import Path

import bdkpython as bdk
import pytest

from thegreycow import datadir
from thegreycow.cli import EXIT_ERROR, EXIT_OK, main
from thegreycow.core.model.detect import ChainInput, ChainOutput, ChainTx
from thegreycow.store import Store
from thegreycow.sync import ChainSource, apply_chain

Capture = pytest.CaptureFixture[str]
A, B, C = "a" * 64, "b" * 64, "c" * 64
FOREIGN = "bcrt1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qzf4jry"


def _descriptor() -> str:
    secret = bdk.DescriptorSecretKey(
        bdk.NetworkKind.TEST, bdk.Mnemonic(bdk.WordCount.WORDS12), None
    )
    desc = bdk.Descriptor.new_bip84(
        secret, bdk.KeychainKind.EXTERNAL, bdk.NetworkKind.TEST
    )
    return str(desc).split("#")[0].replace("/0/*", "/<0;1>/*")


def own_address(path: Path, index: int) -> str:
    with Store.open_dir(path) as store:
        source = ChainSource(store, datadir.config_of(store))
        info = source.wallets[0].peek_address(bdk.KeychainKind.EXTERNAL, index)
        return str(info.address)


@pytest.fixture
def data_dir(tmp_path: Path, capsys: Capture) -> Path:
    """Three cash deposits; the first two are consolidated into C."""
    path = tmp_path / "data"
    args = ["init", str(path), "--descriptor", _descriptor()]
    args += ["--network", "regtest", "--electrum", "tcp://127.0.0.1:1"]
    assert main(args) == EXIT_OK
    first = own_address(path, 0)
    chain = [
        ChainTx(A, (ChainInput("x", 0),), (ChainOutput(0, 300_000, True, first),), 10),
        ChainTx(B, (ChainInput("y", 0),), (ChainOutput(0, 200_000, True),), 11),
        ChainTx("d" * 64, (ChainInput("z", 0),), (ChainOutput(0, 90_000, True),), 12),
        ChainTx(
            C,
            (ChainInput(A, 0), ChainInput(B, 0)),
            (ChainOutput(0, 499_000, True),),
            13,
        ),
    ]
    with Store.open_dir(path) as store:
        apply_chain(store, chain, 20)
    for ref in (f"{A}:0", f"{B}:0", f"{'d' * 64}:0"):
        assert main(["label", str(path), ref, "F2F-anon"]) == EXIT_OK
    capsys.readouterr()
    return path


def run(capsys: Capture, *args: str) -> tuple[int, str]:
    code = main(list(args))
    return code, capsys.readouterr().out


def stored_labels(path: Path) -> str:
    with Store.open_dir(path) as store:
        labels = store.labels()
    return json.dumps([dict(r) for r in labels.records]) if labels else ""


def genome_json(capsys: Capture, path: Path, coin: str) -> dict[str, object]:
    code, out = run(capsys, "genome", str(path), coin, "--json")
    assert code == EXIT_OK
    data: dict[str, object] = json.loads(out)
    return data


def test_reveal_by_address_reaches_the_cluster(data_dir: Path, capsys: Capture) -> None:
    d = str(data_dir)
    address = own_address(data_dir, 0)
    code, out = run(capsys, "reveal", d, "leak", address)
    assert code == EXIT_OK
    assert "Revelación leak: 1 nuevas, 0 ya estaban." in out
    # A:0 and B:0 were spent together into C:0.
    assert "quedan reveladas 3 monedas (1 sin gastar)" in out
    gen = genome_json(capsys, data_dir, f"{C}:0")
    assert "rev:leak" in gen["founders"]  # type: ignore[operator]
    assert gen["anonset"]["leak"] == 1  # type: ignore[index]
    untouched = genome_json(capsys, data_dir, f"{'d' * 64}:0")
    assert "rev:leak" not in untouched["founders"]  # type: ignore[operator]
    assert "leak" in untouched["anonset"]  # type: ignore[operator]


def test_a_file_of_a_leak_keeps_only_what_is_ours(
    data_dir: Path, tmp_path: Path, capsys: Capture
) -> None:
    leak = tmp_path / "leak.csv"
    leak.write_text(
        "address;amount;name\n"
        f"{FOREIGN};1000;someone\n"
        f"{own_address(data_dir, 0)};300000;me\n"
        f"x;{B}:0\n"
        ";;\n"
        f"{C};0;me\n",
        encoding="utf-8",
    )
    code, out = run(
        capsys, "reveal", str(data_dir), "leak", "--file", str(leak), "--json"
    )
    assert code == EXIT_OK
    data = json.loads(out)
    assert data == {
        "name": "leak",
        "added": 3,
        "already": 0,
        "foreign": 1,
        "malformed": 1,
        "coins": 3,
        "unspent": 1,
    }
    assert FOREIGN not in stored_labels(data_dir)
    # Again: everything is already there.
    code, out = run(capsys, "reveal", str(data_dir), "leak", "--file", str(leak))
    assert "0 nuevas, 3 ya estaban" in out
    assert "1 referencias no son de tu cartera" in out
    assert "1 filas sin una dirección" in out


def test_list_and_drop_e42(data_dir: Path, capsys: Capture) -> None:
    """E42: after --drop everything is as before the revelation."""
    d = str(data_dir)
    coin = f"{'d' * 64}:0"
    before = run(capsys, "eval", d, "--coins", f"{C}:0,{coin}", "--json")[1]
    assert run(capsys, "reveal", d)[1].strip() == "No hay revelaciones."
    assert run(capsys, "reveal", d, "leak", f"{A}:0")[0] == EXIT_OK
    listed = run(capsys, "reveal", d, "--json")[1]
    assert json.loads(listed) == [{"name": "leak", "refs": 1, "coins": 3, "unspent": 1}]
    during = run(capsys, "eval", d, "--coins", f"{C}:0,{coin}", "--json")[1]
    assert during != before
    code, out = run(capsys, "reveal", d, "leak", "--drop")
    assert code == EXIT_OK and "1 marcas quitadas" in out
    assert run(capsys, "eval", d, "--coins", f"{C}:0,{coin}", "--json")[1] == before
    assert run(capsys, "reveal", d, "leak", "--drop")[0] == EXIT_ERROR


def test_bad_name_and_nothing_to_reveal(data_dir: Path, capsys: Capture) -> None:
    d = str(data_dir)
    assert main(["reveal", d, "Leak!", f"{A}:0"]) == EXIT_ERROR
    assert "nombre de revelación no válido" in capsys.readouterr().err
    assert main(["reveal", d, "leak"]) == EXIT_ERROR
    assert "no hay ninguna referencia" in capsys.readouterr().err


def test_an_unused_address_is_kept_and_survives_an_export(
    data_dir: Path, tmp_path: Path, capsys: Capture
) -> None:
    """An own address that has not received yet (E41) is kept, and the
    revelation travels in the exported labels."""
    d = str(data_dir)
    unused = own_address(data_dir, 5)
    code, out = run(capsys, "reveal", d, "invoice", unused)
    assert code == EXIT_OK and "1 nuevas" in out
    assert "tgc:rev:invoice" in stored_labels(data_dir)
    exported = tmp_path / "labels.jsonl"
    assert main(["labels", "export", d, str(exported)]) == EXIT_OK
    records = [json.loads(line) for line in exported.read_text().splitlines()]
    assert {"type": "addr", "ref": unused, "label": "tgc:rev:invoice"} in records
