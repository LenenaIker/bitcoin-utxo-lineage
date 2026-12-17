"""Characterization of the commands that write, on a data directory, from
``init`` to a returned roundtrip (tests/golden; see tests/characterization.py).
Generated from a6cd20a.

There is no network: the chain comes from ``ChainSource.scan`` and
``chain_txs`` replaced in ``thegreycow.sync``, and the PSBT from ``build``
replaced in ``thegreycow.datadir``, so the replacements do not depend on how
the command line is laid out. The descriptor comes from a fixed mnemonic, so
the addresses are always the same. The temporary directory is written as
``<DIR>``."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace

import bdkpython as bdk
import pytest
from characterization import check, run_main

from thegreycow import datadir
from thegreycow.cli import main
from thegreycow.core.model.detect import ChainInput, ChainOutput, ChainTx
from thegreycow.store import Store
from thegreycow.sync import ChainSource

MNEMONIC = (
    "abandon abandon abandon abandon abandon abandon abandon abandon abandon "
    "abandon abandon about"
)
SHOP = "bcrt1q" + "q" * 38
SERVICE = "bcrt1q" + "p" * 38


def _descriptor() -> str:
    secret = bdk.DescriptorSecretKey(
        bdk.NetworkKind.TEST, bdk.Mnemonic.from_string(MNEMONIC), None
    )
    desc = bdk.Descriptor.new_bip84(
        secret, bdk.KeychainKind.EXTERNAL, bdk.NetworkKind.TEST
    )
    return str(desc).split("#")[0].replace("/0/*", "/<0;1>/*")


def _txid(coins: Sequence[str], to: str, amount: int) -> str:
    return hashlib.sha256(f"{list(coins)}|{to}|{amount}".encode()).hexdigest()


def _fake_build(
    source: object, coins: Sequence[str], to: str, amount: int, fees: object
) -> object:
    """A PSBT that names what it spends, with a txid that follows from it."""
    text = f"psbt:{','.join(coins)}>{to}:{amount}"
    psbt = SimpleNamespace(serialize=lambda: text)
    return SimpleNamespace(psbt=psbt, txid=_txid(coins, to, amount))


DEN = 5_000_000
FIRST = [
    ChainTx("aa", (ChainInput("x", 0),), (ChainOutput(0, 300_000, True),), 10),
    ChainTx(
        "bb",
        (ChainInput("y", 0),),
        (ChainOutput(0, 9, False), ChainOutput(1, 200_000, True)),
        11,
    ),
    ChainTx("dd", (ChainInput("x2", 0),), (ChainOutput(0, 6_000_000, True),), 12),
    ChainTx(
        "cj",
        (ChainInput("dd", 0), ChainInput("f1", 0), ChainInput("f2", 0)),
        (
            ChainOutput(0, DEN, True),
            ChainOutput(1, DEN, False),
            ChainOutput(2, DEN, False),
            ChainOutput(3, 990_000, True),
        ),
        13,
    ),
    ChainTx("ee", (ChainInput("x3", 0),), (ChainOutput(0, 450_000, True),), 14),
]


class FakeChain:
    """What ``ChainSource.scan`` finds: a list of transactions and a tip."""

    def __init__(self) -> None:
        self.txs: list[ChainTx] = list(FIRST)
        self.tip = 20

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        chain = self

        def scan(self: ChainSource, progress: object = None) -> int:
            return chain.tip

        def chain_txs(self: ChainSource) -> list[ChainTx]:
            return list(chain.txs)

        monkeypatch.setattr(ChainSource, "scan", scan)
        monkeypatch.setattr(ChainSource, "chain_txs", chain_txs)


@pytest.fixture(autouse=True)
def fixed_width(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "100")


def _address(path: Path, index: int) -> str:
    with Store.open_dir(path) as store:
        source = ChainSource(store, datadir.config_of(store))
        info = source.wallets[0].peek_address(bdk.KeychainKind.EXTERNAL, index)
        return str(info.address)


def test_a_data_directory_from_init_to_a_returned_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chain = FakeChain()
    chain.install(monkeypatch)
    monkeypatch.setattr(datadir, "build", _fake_build)
    path = tmp_path / "data"
    d = str(path)
    fixed = {str(tmp_path): "<DIR>"}
    blocks: list[str] = []

    def tgc(*argv: str, stdin: str | None = None) -> None:
        for lang in ("es", "en"):
            blocks.append(run_main(main, [*argv, "--lang", lang], fixed, stdin=stdin))

    def tgc_once(*argv: str, stdin: str | None = None) -> None:
        """Commands that change the directory run once, in Spanish."""
        blocks.append(run_main(main, list(argv), fixed, stdin=stdin))

    init = ["init", d, "--descriptor", _descriptor(), "--network", "regtest"]
    tgc_once(*init, "--electrum", "tcp://127.0.0.1:1")
    tgc_once(*init, "--electrum", "tcp://127.0.0.1:1")  # already there
    tgc("net", d)
    tgc("net", d, "--json")
    tgc_once("sync", d)
    tgc("sync", d, "--json")
    tgc("label", d)
    tgc("label", d, "aa:0")
    tgc_once("label", d, "aa", "KYC:Kraken")
    tgc_once("label", d, "bb:1", "KYC:Kraken")
    tgc_once("label", d, "dd", "KYC:Bitstamp")
    tgc_once("label", d, "ee:0", "F2F-anon")
    tgc_once("label", d, "zz:0", "KYC")
    tgc("coinjoin", "list", d)
    tgc("coinjoin", "list", d, "--json")
    tgc("eval", d, "--coins", "cj:0")
    tgc_once("coinjoin", "confirm", d, "cj", "--coordinator", "kruw")
    tgc("coinjoin", "list", d)
    tgc("sync", d)
    for cmd in (
        ["eval", d, "--coins", "aa:0,bb:1"],
        ["eval", d, "--coins", "cj:0,cj:3"],
        ["eval", d, "--coins", "aa:0", "--coinjoin"],
        ["genome", d, "cj:0"],
        ["max", d, "--feerate", "2"],
        ["pockets", d],
        ["exclusions", d],
        ["exclusions", d, "--rpc"],
        ["profile", d],
    ):
        tgc(*cmd)
        tgc(*cmd, "--json")

    send = ["send", d, "--to", SHOP, "--feerate", "2"]
    tgc(*send, "--amount", "100000")
    tgc(*send, "--amount", "100000", "--json")
    tgc(*send, "--amount", "100000", "--option", "2")
    tgc(*send, "--amount", "100000", "--exclude", "aa:0")
    tgc(*send, "--amount", "90000000")
    tgc(*send, "--max")
    tgc(*send, "--max", "--json")
    psbt = tmp_path / "pay.psbt"
    tgc_once(*send, "--amount", "100000", "--psbt", str(psbt))
    tgc_once(*send, "--amount", "100000", "--psbt", str(psbt))  # exists
    blocks.append("# pay.psbt\n" + psbt.read_text("ascii") + "\n")

    tgc_once("profile", d, "--base", "strict", "--set", "a_min=10")
    tgc("profile", d)
    tgc_once("profile", d, "--reset")
    tgc_once("profile", d, "--base", "standard")

    labels = tmp_path / "labels.jsonl"
    tgc_once("labels", "export", d, str(labels))
    blocks.append("# labels.jsonl\n" + labels.read_text("utf-8") + "\n")
    tgc_once("labels", "export", d, str(labels))  # exists
    tgc("labels", "import", d, str(labels))

    back, other = _address(path, 7), _address(path, 8)
    tgc("roundtrip", "plan", d, "--amount", "250000", "--feerate", "2")
    tgc_once("roundtrip", "new", d, "c1", "--kind", "fedimint", "--return", back)
    tgc_once("roundtrip", "new", d, "c2", "--kind", "zcash", "--return", other)
    tgc_once("roundtrip", "new", d, "Bad", "--kind", "zcash", "--return", other)
    tgc_once("roundtrip", "config", d)
    tgc_once("roundtrip", "config", d, "--min-wait", "500", "--tolerance", "3")
    tgc_once("roundtrip", "config", d, "--fee", "fedimint=1+100", "--planned", "250000")
    tgc("roundtrip", "config", d)
    cut_send = ["roundtrip", "send", d, "c1", "--coin", "aa:0", "--to", SERVICE]
    tgc("roundtrip", "list", d)
    tgc_once(*cut_send, "--feerate", "2")
    tgc("roundtrip", "list", d)
    tgc("roundtrip", "list", d, "--json")

    # The coin goes out to the service and, much later, comes back.
    amount = 299_780  # what the roundtrip send above sends
    out_txid = _txid(["aa:0"], SERVICE, amount)
    chain.txs.append(
        ChainTx(out_txid, (ChainInput("aa", 0),), (ChainOutput(0, amount, False),), 30)
    )
    chain.txs.append(
        ChainTx(
            "rr", (ChainInput("svc", 0),), (ChainOutput(0, 296_000, True, back),), 2000
        )
    )
    chain.tip = 2010
    tgc_once("sync", d)
    tgc("roundtrip", "list", d)
    tgc_once("label", d, "rr:0", "KYC:Kraken")
    tgc_once("roundtrip", "return", d, "c1", "rr:0")
    tgc("roundtrip", "list", d)
    tgc("roundtrip", "list", d, "--json")
    tgc("eval", d, "--coins", "rr:0,bb:1")
    tgc_once("roundtrip", "drop", d, "c1")
    tgc_once("roundtrip", "drop", d, "c2")
    tgc("roundtrip", "list", d)

    # Two cuts with the same unused return address: the second is refused
    # (it used to replace the first; found while generating these outputs).
    same = _address(path, 9)
    tgc_once("roundtrip", "new", d, "c3", "--kind", "cashu", "--return", same)
    tgc_once("roundtrip", "new", d, "c4", "--kind", "monero", "--return", same)
    tgc("roundtrip", "list", d)

    tgc_once("passwd", d, "--password-stdin", stdin="\nnueva\n")
    tgc_once("eval", d, "--coins", "bb:1", "--password-stdin", stdin="mala\n")
    tgc_once("eval", d, "--coins", "bb:1", "--password-stdin", stdin="nueva\n")
    check("cli/data-dir.txt", "".join(blocks))
