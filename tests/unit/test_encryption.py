"""Encryption at rest: nothing of the wallet in plain text in the data
directory, a wrong password changes nothing, and a migration cut halfway
loses nothing."""

from __future__ import annotations

import hashlib
import io
import sqlite3
import sys
from pathlib import Path
from typing import Any

import bdkpython as bdk
import pytest
import sqlcipher3
from test_cli_data_dir import descriptors

from thegreycow import cli, datadir, store
from thegreycow.bdkstate import StorePersistence, dumps, loads
from thegreycow.cli import EXIT_ERROR, EXIT_OK, main
from thegreycow.core.model.detect import ChainInput, ChainOutput, ChainTx
from thegreycow.store import Store, StoreError
from thegreycow.sync import ChainConfig, ChainSource, apply_chain, save_config

Capture = pytest.CaptureFixture[str]
SECRET = "una contraseña larga"
DEPOSIT = "ab" * 32
PAYMENT = "cd" * 32
CHAIN = [
    ChainTx(DEPOSIT, (ChainInput("ef" * 32, 0),), (ChainOutput(0, 300_000, True),), 10),
    ChainTx(
        PAYMENT,
        (ChainInput(DEPOSIT, 0),),
        (ChainOutput(0, 100_000, False), ChainOutput(1, 199_000, True)),
        11,
    ),
]


def tgc(
    capsys: Capture,
    monkeypatch: pytest.MonkeyPatch,
    *args: str,
    stdin: str | None = None,
) -> tuple[int, str, str]:
    argv = list(args)
    if stdin is not None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
        argv.append("--password-stdin")
    code = main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def init_args(path: Path, public: str) -> list[str]:
    return [
        "init",
        str(path),
        "--descriptor",
        public,
        "--network",
        "regtest",
        "--electrum",
        "tcp://127.0.0.1:1",
    ]


def make(
    path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch, password: str
) -> str:
    """An encrypted data directory with a deposit, a payment and a label;
    returns its descriptor."""
    public, _ = descriptors()
    code, _, _ = tgc(
        capsys, monkeypatch, *init_args(path, public), stdin=password + "\n"
    )
    assert code == EXIT_OK
    with Store.open_dir(path, password) as st:
        apply_chain(st, CHAIN, 20)
    code, _, err = tgc(
        capsys,
        monkeypatch,
        "label",
        str(path),
        DEPOSIT,
        "KYC:Kraken",
        stdin=password + "\n",
    )
    assert code == EXIT_OK, err
    return public


def plain_dir(path: Path) -> str:
    """A data directory as v0.2 to v0.6 left it: a plain store and a BDK
    database; returns its descriptor."""
    path.mkdir()
    db = sqlite3.connect(path / "tgc.sqlite")
    db.execute("CREATE TABLE start (x)")
    db.execute("DROP TABLE start")
    db.close()
    public, _ = descriptors()
    config = ChainConfig((public,), "regtest", "tcp://127.0.0.1:1")
    with Store.open_dir(path) as st:
        assert not st.encrypted
        save_config(st, config)
        apply_chain(st, CHAIN, 20)
        st.upsert_label({"type": "tx", "ref": DEPOSIT, "label": "tgc:KYC:Kraken"})
        ChainSource(st, config).persist()
    assert (path / "bdk-0.sqlite").exists()
    return public


def everything(path: Path) -> bytes:
    return b"".join(p.read_bytes() for p in sorted(path.iterdir()) if p.is_file())


def digest(path: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in path.iterdir()}


def contents(path: Path, password: str) -> Any:
    with Store.open_dir(path, password) as st:
        wf = st.load()
        return wf.wallet, wf.labels, st.get_json("chain")


@pytest.mark.parametrize("password", [SECRET, ""])
def test_nothing_of_the_wallet_in_plain_text(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch, password: str
) -> None:
    path = tmp_path / "data"
    public = make(path, capsys, monkeypatch, password)
    assert [p.name for p in path.iterdir()] == ["tgc.sqlite"]
    raw = everything(path)
    xpub = public.split("]")[1].split("/")[0]
    for text in (xpub, "wpkh", DEPOSIT, PAYMENT, "Kraken", "SQLite format"):
        assert text.encode() not in raw, text


def test_any_sqlcipher_tool_opens_it_with_the_passphrase(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "data"
    make(path, capsys, monkeypatch, SECRET)
    db = sqlcipher3.connect(str(path / "tgc.sqlite"))
    db.execute(f"PRAGMA key = '{store.KEY_PREFIX}{SECRET}'")
    assert db.execute("SELECT schema FROM version").fetchone() == (3,)
    db.close()


def test_a_wrong_password_says_so_and_touches_nothing(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "data"
    make(path, capsys, monkeypatch, SECRET)
    before = digest(path)
    code, _, err = tgc(capsys, monkeypatch, "sync", str(path), stdin="mala\n")
    assert code == EXIT_ERROR
    assert "Contraseña incorrecta" in err and "file is not" not in err
    assert digest(path) == before
    code, _, _ = tgc(capsys, monkeypatch, "label", str(path), stdin=SECRET + "\n")
    assert code == EXIT_OK


def test_the_password_is_asked_once_per_command(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``eval`` opens the store twice; one line on stdin is enough."""
    path = tmp_path / "data"
    make(path, capsys, monkeypatch, SECRET)
    # Whom the payment paid, declared: its change does not wait for it (R0).
    code, _, err = tgc(
        capsys,
        monkeypatch,
        "label",
        str(path),
        f"{PAYMENT}:payee",
        "F2F-anon",
        stdin=SECRET + "\n",
    )
    assert code == EXIT_OK, err
    code, _, err = tgc(
        capsys,
        monkeypatch,
        "eval",
        str(path),
        "--coins",
        f"{PAYMENT}:1",
        stdin=SECRET + "\n",
    )
    assert code == EXIT_OK, err


def test_passwd_changes_it(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "data"
    make(path, capsys, monkeypatch, SECRET)
    before = contents(path, SECRET)
    code, out, err = tgc(
        capsys, monkeypatch, "passwd", str(path), stdin=f"{SECRET}\nnueva\n"
    )
    assert code == EXIT_OK and "Contraseña cambiada" in out
    with pytest.raises(store.WrongPassword):
        Store.open_dir(path, SECRET)
    assert contents(path, "nueva") == before
    code, _, err = tgc(capsys, monkeypatch, "passwd", str(path), stdin="nueva\n\n")
    assert code == EXIT_OK
    assert "Sin contraseña, cualquiera que copie este directorio lo lee" in err
    assert contents(path, "") == before


def test_init_asks_twice_on_the_terminal(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    typed = iter(["una", "otra"])
    monkeypatch.setattr(cli.common, "_tty_password", lambda prompt: next(typed))
    public, _ = descriptors()
    code, _, err = tgc(capsys, monkeypatch, *init_args(tmp_path / "d", public))
    assert code == EXIT_ERROR and "no coinciden" in err
    assert not datadir.has_store(tmp_path / "d")


def test_an_empty_password_is_warned_about_once(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    public, _ = descriptors()
    path = tmp_path / "d"
    code, _, err = tgc(capsys, monkeypatch, *init_args(path, public))
    assert code == EXIT_OK
    assert "Sin contraseña, cualquiera que copie este directorio lo lee" in err
    code, _, err = tgc(capsys, monkeypatch, "label", str(path))
    assert code == EXIT_OK and "Sin contraseña" not in err


@pytest.mark.real_terminal
def test_without_a_terminal_it_points_to_password_stdin(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "data"
    store_ = Store.open_dir(path, SECRET)
    save_config(store_, ChainConfig((descriptors()[0],), "regtest", "tcp://x:1"))
    store_.close()
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    code, _, err = tgc(capsys, monkeypatch, "label", str(path))
    assert code == EXIT_ERROR and "--password-stdin" in err
    code, _, err = tgc(capsys, monkeypatch, "label", str(path), stdin="")
    assert code == EXIT_ERROR and "falta una línea" in err


def test_a_plain_directory_opens_with_a_warning(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "old"
    plain_dir(path)

    def never(prompt: str) -> str:
        raise AssertionError("a plain store needs no password")

    monkeypatch.setattr(cli.common, "_tty_password", never)
    code, _, err = tgc(capsys, monkeypatch, "label", str(path))
    assert code == EXIT_OK
    assert "no está cifrado" in err and "tgc encrypt" in err
    code, _, err = tgc(capsys, monkeypatch, "passwd", str(path))
    assert code == EXIT_ERROR and "tgc encrypt" in err


def test_encrypt_migrates_a_plain_directory(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "old"
    plain_dir(path)
    before = contents(path, "")
    code, out, err = tgc(
        capsys, monkeypatch, "encrypt", str(path), "--yes", stdin=SECRET + "\n"
    )
    assert code == EXIT_OK, err
    assert "bdk-0.sqlite" in err and "tgc.sqlite" in err
    assert "está cifrado" in out
    assert [p.name for p in path.iterdir()] == ["tgc.sqlite"]
    assert not datadir.is_plain(path)
    assert contents(path, SECRET) == before
    assert b"Kraken" not in everything(path)
    code, _, err = tgc(
        capsys, monkeypatch, "encrypt", str(path), "--yes", stdin=SECRET + "\n"
    )
    assert code == EXIT_ERROR and "ya está cifrado" in err


def test_a_migration_cut_halfway_loses_nothing(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "old"
    plain_dir(path)
    before = contents(path, "")
    plain = digest(path)
    datadir.encrypt(path, SECRET)  # the copy is made, then the process dies
    assert {k: v for k, v in digest(path).items() if k in plain} == plain
    assert contents(path, "") == before
    (path / datadir.ENCRYPTING).write_bytes(b"half a copy")
    code, _, err = tgc(
        capsys, monkeypatch, "encrypt", str(path), "--yes", stdin=SECRET + "\n"
    )
    assert code == EXIT_OK, err
    assert contents(path, SECRET) == before


def test_bdk_files_left_by_a_cut_after_the_rename_go_on_retry(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "old"
    plain_dir(path)
    datadir.encrypt(path, SECRET)
    (path / datadir.ENCRYPTING).replace(path / "tgc.sqlite")  # died right here
    assert (path / "bdk-0.sqlite").exists()
    code, _, err = tgc(
        capsys, monkeypatch, "encrypt", str(path), "--yes", stdin=SECRET + "\n"
    )
    assert code == EXIT_OK, err
    assert [p.name for p in path.iterdir()] == ["tgc.sqlite"]


def test_encrypt_without_agreement_changes_nothing(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "old"
    plain_dir(path)
    plain = digest(path)
    monkeypatch.setattr(cli.setup, "_confirm", lambda prompt: False)
    code, out, _ = tgc(capsys, monkeypatch, "encrypt", str(path), stdin=SECRET + "\n")
    assert code == EXIT_OK and "No se ha borrado nada" in out
    assert digest(path) == plain
    monkeypatch.setattr(cli.setup, "_confirm", lambda prompt: None)  # no terminal
    code, _, err = tgc(capsys, monkeypatch, "encrypt", str(path), stdin=SECRET + "\n")
    assert code == EXIT_ERROR and "--yes" in err
    assert digest(path) == plain


def test_a_copy_that_differs_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "old"
    plain_dir(path)
    plain = digest(path)
    seen = iter([{"a": [(1,)]}, {"a": [(2,)]}])
    monkeypatch.setattr(store, "_rows", lambda db: next(seen))
    with pytest.raises(StoreError, match="differs"):
        datadir.encrypt(path, SECRET)
    assert {k: v for k, v in digest(path).items() if k in plain} == plain


def test_bdk_state_round_trips_through_the_store(tmp_path: Path) -> None:
    public, _ = descriptors()
    desc = bdk.Descriptor(public, bdk.NetworkKind.TEST)
    receive, change = desc.to_single_descriptors()
    with Store.open_dir(tmp_path, SECRET) as st:
        own = StorePersistence(st, public)
        persister = bdk.Persister.custom(own)
        wallet = bdk.Wallet.create_from_two_path_descriptor(
            desc, bdk.Network.REGTEST, persister
        )
        wallet.persist(persister)
        wallet.reveal_addresses_to(bdk.KeychainKind.EXTERNAL, 4)
        wallet.persist(persister)
        assert len(st.bdk_changesets(public)) == 2
    with Store.open_dir(tmp_path, SECRET) as st:
        own = StorePersistence(st, public)
        again = bdk.Wallet.load(receive, change, bdk.Persister.custom(own))
        assert again.derivation_index(bdk.KeychainKind.EXTERNAL) == 4
        (row,) = st.bdk_changesets(public)
        assert dumps(loads(row)) == row
