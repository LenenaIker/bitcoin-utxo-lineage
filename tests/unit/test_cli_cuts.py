"""``tgc roundtrip`` on a data directory, without network."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import bdkpython as bdk
import pytest

from thegreycow import cli, datadir
from thegreycow.cli import EXIT_BLOCKED, EXIT_ERROR, EXIT_OK, main
from thegreycow.core.model.detect import ChainInput, ChainOutput, ChainTx
from thegreycow.store import Store
from thegreycow.sync import ChainSource, apply_chain
from thegreycow.wallet_file import load

Capture = pytest.CaptureFixture[str]
SERVICE = "bcrt1q" + "q" * 38


def _descriptor() -> str:
    secret = bdk.DescriptorSecretKey(
        bdk.NetworkKind.TEST, bdk.Mnemonic(bdk.WordCount.WORDS12), None
    )
    desc = bdk.Descriptor.new_bip84(
        secret, bdk.KeychainKind.EXTERNAL, bdk.NetworkKind.TEST
    )
    return str(desc).split("#")[0].replace("/0/*", "/<0;1>/*")


BASE_CHAIN = [
    ChainTx("aa", (ChainInput("x", 0),), (ChainOutput(0, 300_000, True),), 10),
    ChainTx("bb", (ChainInput("y", 0),), (ChainOutput(0, 200_000, True),), 11),
]


@pytest.fixture
def data_dir(tmp_path: Path, capsys: Capture) -> Path:
    path = tmp_path / "data"
    args = ["init", str(path), "--descriptor", _descriptor()]
    args += ["--network", "regtest", "--electrum", "tcp://127.0.0.1:1"]
    assert main(args) == EXIT_OK
    with Store.open_dir(path) as store:
        apply_chain(store, BASE_CHAIN, 20)
    for ref in ("aa:0", "bb:0"):
        assert main(["label", str(path), ref, "KYC:Kraken"]) == EXIT_OK
    capsys.readouterr()
    return path


def own_address(path: Path, index: int) -> str:
    with Store.open_dir(path) as store:
        source = ChainSource(store, datadir.config_of(store))
        info = source.wallets[0].peek_address(bdk.KeychainKind.EXTERNAL, index)
        return str(info.address)


def run(capsys: Capture, *args: str) -> tuple[int, str]:
    code = main(list(args))
    return code, capsys.readouterr().out


def fake_build(monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, ...]]:
    calls: list[tuple[object, ...]] = []

    def build(
        source: object, coins: object, to: object, amount: object, fees: object
    ) -> object:
        calls.append((coins, to, amount, fees))
        psbt = SimpleNamespace(serialize=lambda: "cHNidP8=")
        return SimpleNamespace(psbt=psbt, txid="ab" * 32)

    monkeypatch.setattr(datadir, "build", build)
    return calls


def test_a_return_address_belongs_to_one_cut(data_dir: Path, capsys: Capture) -> None:
    """A second cut on the address of another would replace it, since a cut
    is a label of its return address (found by the characterization tests,
    Session 27)."""
    d = str(data_dir)
    back = own_address(data_dir, 7)
    assert (
        run(capsys, "roundtrip", "new", d, "c1", "--kind", "cashu", "--return", back)[0]
        == EXIT_OK
    )
    code = main(["roundtrip", "new", d, "c2", "--kind", "monero", "--return", back])
    assert code == EXIT_ERROR
    err = capsys.readouterr().err
    assert f"La dirección {back} ya es la de vuelta del roundtrip c1" in err
    code, out = run(capsys, "roundtrip", "list", d, "--json")
    assert [c["id"] for c in json.loads(out)] == ["c1"]


def test_a_whole_cut(
    data_dir: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = str(data_dir)
    back = own_address(data_dir, 7)
    code, out = run(
        capsys, "roundtrip", "new", d, "c1", "--kind", "fedimint", "--return", back
    )
    assert code == EXIT_OK and "c1" in out
    assert (
        run(capsys, "roundtrip", "new", d, "c1", "--kind", "zcash", "--return", back)[0]
        == EXIT_ERROR
    )
    assert (
        run(capsys, "roundtrip", "new", d, "Bad", "--kind", "zcash", "--return", back)[
            0
        ]
        == EXIT_ERROR
    )
    other = "bcrt1q" + "p" * 38
    assert (
        run(capsys, "roundtrip", "new", d, "c2", "--kind", "zcash", "--return", other)[
            0
        ]
        == EXIT_ERROR
    )

    calls = fake_build(monkeypatch)
    code, out = run(
        capsys,
        *("roundtrip", "send", d, "c1", "--coin", "aa:0", "--to", SERVICE),
        *("--feerate", "2", "--json"),
    )
    assert code == EXIT_OK
    data = json.loads(out)
    ((coins, to, amount, fees),) = calls
    assert list(coins) == ["aa:0"] and to == SERVICE  # type: ignore[call-overload]
    assert amount == data["amount"] == 300_000 - fees.fee  # type: ignore[attr-defined]
    assert fees.change == 0  # type: ignore[attr-defined]

    code, out = run(capsys, "roundtrip", "list", d, "--json")
    (cut,) = json.loads(out)
    assert cut["state"] == "planned" and cut["to_send"] == ["aa:0"]
    assert cut["kind"] == "fedimint" and cut["addresses"] == [back]

    # The coin goes out and, much later, comes back to the reserved address.
    chain = [
        *BASE_CHAIN,
        ChainTx("cc", (ChainInput("aa", 0),), (ChainOutput(0, amount, False),), 30),  # type: ignore[arg-type]
        ChainTx(
            "dd",
            (ChainInput("z", 0),),
            (ChainOutput(0, 150_000, True, back),),
            2000,
        ),
    ]
    with Store.open_dir(data_dir) as store:
        apply_chain(store, chain, 2010)
        wf = store.load()
    code, out = run(capsys, "roundtrip", "list", d, "--json")
    (cut,) = json.loads(out)
    assert cut["state"] == "returned" and cut["quality"] == "strong"
    assert cut["returns"][0]["coins"] == ["dd:0"]
    assert datadir.unlabelled(wf.wallet) == []
    lines = cli.setup._sync_cut_lines(wf, data_dir, "es")
    assert lines == ["- Roundtrip c1: " + _strong("c1")]

    code, out = run(capsys, "roundtrip", "config", d, "--min-wait", "5000", "--json")
    assert code == EXIT_OK and json.loads(out)["min_wait_blocks"] == 5000
    code, out = run(capsys, "roundtrip", "list", d)
    assert "menos de los 5.000" in out

    assert run(capsys, "roundtrip", "drop", d, "c1")[0] == EXIT_ERROR
    assert run(capsys, "roundtrip", "return", d, "c1", "bb:0")[0] == EXIT_OK
    code, out = run(capsys, "roundtrip", "list", d, "--json")
    returns = json.loads(out)[0]["returns"]
    assert sorted(c for r in returns for c in r["coins"]) == ["bb:0", "dd:0"]


def _strong(cut: str) -> str:
    return (
        f"El roundtrip {cut} es fuerte: la vuelta no conserva la ascendencia "
        "de lo enviado, pero sí su grupo."
    )


def test_drop_a_planned_cut(data_dir: Path, capsys: Capture) -> None:
    d = str(data_dir)
    back = own_address(data_dir, 3)
    assert (
        run(capsys, "roundtrip", "new", d, "c2", "--kind", "monero", "--return", back)[
            0
        ]
        == EXIT_OK
    )
    assert run(capsys, "roundtrip", "drop", d, "c2")[0] == EXIT_OK
    assert json.loads(run(capsys, "roundtrip", "list", d, "--json")[1]) == []


def test_a_blocked_send(
    data_dir: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = str(data_dir)
    assert main(["label", d, "bb:0", "P2P-trace"]) == EXIT_OK
    back = own_address(data_dir, 4)
    main(["roundtrip", "new", d, "c1", "--kind", "cashu", "--return", back])
    fake_build(monkeypatch)
    send = ["roundtrip", "send", d, "c1", "--to", SERVICE, "--feerate", "2"]
    assert run(capsys, *send, "--coin", "aa:0")[0] == EXIT_OK
    code, out = run(capsys, *send, "--coin", "bb:0")
    assert code == EXIT_BLOCKED
    assert "grupos distintos" in out


def test_config_and_plan(data_dir: Path, capsys: Capture) -> None:
    d = str(data_dir)
    code, out = run(
        capsys,
        *("roundtrip", "config", d, "--fee", "monero=2.5+1000", "--tolerance", "10"),
        *("--offer", "serious", "--planned", "600000"),
    )
    assert code == EXIT_OK
    assert "  Monero: 2,50 % + 1.000 sats" in out
    assert "también ante aviso fuerte" in out
    assert "600.000 sats" in out
    code, out = run(
        capsys, "roundtrip", "config", d, "--fee", "monero=default", "--json"
    )
    assert json.loads(out)["fees"] == {}
    assert run(capsys, "roundtrip", "config", d, "--fee", "paypal=1")[0] == EXIT_ERROR
    code, out = run(
        capsys, "roundtrip", "plan", d, "--amount", "450000", "--feerate", "2", "--json"
    )
    assert code == EXIT_OK
    plan = json.loads(out)["plan"]
    assert sorted(plan["coins"]) == ["aa:0", "bb:0"]
    with Store.open_dir(data_dir) as store:
        wf = store.load()
    (line,) = cli.setup._sync_cut_lines(wf, data_dir, "es")
    assert "pago grande previsto (600.000 sats)" in line
    assert "tampoco con un roundtrip" in line


def test_marks_of_two_cuts_live_together(data_dir: Path) -> None:
    """A return of c1 sent to c2 keeps its return mark, and forgetting c2
    only removes c2's words."""
    from thegreycow import cutdata
    from thegreycow.bip329 import CUT_TAG
    from thegreycow.core import CutKind

    with Store.open_dir(data_dir) as store:
        cutdata.new_cut(store, None, "c1", CutKind.FEDIMINT, own_address(data_dir, 5))
        cutdata.new_cut(store, None, "c2", CutKind.CASHU, own_address(data_dir, 6))
        cutdata.mark_return(store, "c1", "aa:0")
        cutdata._set_word(store, "output", "aa:0", CUT_TAG, "tgc:cut:c2")
        record = store.labels().find("output", "aa:0")  # type: ignore[union-attr]
        assert record is not None
        assert cut_words(record["label"]) == ["tgc:return:c1", "tgc:cut:c2"]
        cuts = {c.id: c for c in store.load().wallet.cuts}
        assert cuts["c1"].returns == cuts["c2"].sent == ("aa:0",)
        cutdata.drop_cut(store, "c2")
        record = store.labels().find("output", "aa:0")  # type: ignore[union-attr]
        assert record is not None
        assert cut_words(record["label"]) == ["tgc:return:c1"]
        assert "tgc:KYC:Kraken" in record["label"]


def test_orphan_cut_can_be_dropped(data_dir: Path) -> None:
    """A cut with a return and nothing sent is an orphan: dropping it is
    allowed and its return becomes a plain deposit again."""
    from thegreycow import cutdata
    from thegreycow.core import CutKind, cut_status

    with Store.open_dir(data_dir) as store:
        cutdata.new_cut(store, None, "c1", CutKind.FEDIMINT, own_address(data_dir, 5))
        cutdata.mark_return(store, "c1", "aa:0")
        wallet = store.load().wallet
        (cut,) = wallet.cuts
        assert cut_status(wallet, cut).quality.value == "orphan"
        cutdata.drop_cut(store, "c1")
        assert store.load().wallet.cuts == ()
        record = store.labels().find("output", "aa:0")  # type: ignore[union-attr]
        assert record is not None
        assert cut_words(record["label"]) == []
        assert "tgc:KYC:Kraken" in record["label"]


def cut_words(label: str) -> list[str]:
    return [w for w in label.split() if w.startswith(("tgc:cut:", "tgc:return:"))]


def test_plan_says_when_no_cut_is_needed(data_dir: Path, capsys: Capture) -> None:
    d = str(data_dir)
    plan = ["roundtrip", "plan", d, "--feerate", "2"]
    code, out = run(capsys, *plan, "--amount", "100000", "--json")
    data = json.loads(out)
    assert code == EXIT_OK and data["needed"] is False
    assert data["alternatives"] == []  # both coins are of the same group
    code, out = run(capsys, *plan, "--amount", "100000")
    assert "No hace falta un roundtrip" in out
    assert "envía 1 moneda a un roundtrip con" in out and "Motivo:" not in out


def test_there_is_no_cut_command(capsys: Capture) -> None:
    """``tgc cut`` became ``tgc roundtrip``, without an alias."""
    with pytest.raises(SystemExit) as stop:
        main(["cut", "list", "x"])
    assert stop.value.code == EXIT_ERROR
    assert "roundtrip" in capsys.readouterr().err


EXAMPLE = Path(__file__).parents[2] / "examples" / "cartera-completa.yaml"


def test_the_plan_says_why(capsys: Capture) -> None:
    """What is wanted, what fits without a roundtrip and what it costs."""
    plan = ["roundtrip", "plan", str(EXAMPLE), "--amount", "2400000"]
    code, out = run(capsys, *plan, "--feerate", "2", "--lang", "en")
    assert code == EXIT_OK and "No roundtrip is needed" not in out
    why = out.splitlines()[0]
    assert why.startswith(
        "Why: you want to pay 2,400,000 sats and, without a roundtrip, at most "
        "2,378,692 can be paid without a block. With one it fits, for about "
    )


def test_send_says_why_it_offers_one(capsys: Capture) -> None:
    from types import SimpleNamespace as Ns

    from thegreycow.cli.spend import _print_cut_offer
    from thegreycow.core import plan_cut

    wf = load(EXAMPLE)
    args = Ns(amount=2_400_000, feerate=2.0, destination=None, exclude=[], lang="es")
    plan = plan_cut(wf.wallet, wf.active, args.amount, args.feerate)
    sent = Ns(cut_offered=plan, wallet=wf.wallet, profile=wf.active)
    _print_cut_offer(sent, args, sys.stdout)  # type: ignore[arg-type]
    offer, why, *_ = capsys.readouterr().out.splitlines()
    assert offer.startswith("Un roundtrip lo liberaría")
    assert "quieres pagar 2.400.000 sats" in why
    assert "caben como mucho 2.378.692 sin bloqueo" in why
    # With a smaller payment nothing is claimed about what does not fit.
    args.amount = 1_000_000
    _print_cut_offer(sent, args, sys.stdout)  # type: ignore[arg-type]
    assert "Motivo:" not in capsys.readouterr().out


def test_a_sync_says_what_the_planned_payment_costs(capsys: Capture) -> None:
    (*_, line) = cli.setup._sync_cut_lines(load(EXAMPLE), EXAMPLE, "es")
    assert "ya no cabe sin bloqueo: como mucho " in line
    assert "Con un roundtrip sí, por unos " in line
    # The command it suggests runs as it is written.
    command = line.split(": tgc ")[1].split()
    assert command[:2] == ["roundtrip", "plan"]
    code, out = run(capsys, *command)
    assert code == EXIT_OK and "Motivo: quieres pagar 2.400.000 sats" in out
