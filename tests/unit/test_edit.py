"""Assumptions for the demo simulator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from thegreycow.cli import main
from thegreycow.core.model.domain import FounderClass, TxType, Wallet
from thegreycow.core.model.edit import (
    EditError,
    add_consolidation,
    add_deposit,
    add_payment,
    add_round,
)
from thegreycow.core.privacy.evaluate import evaluate_spend
from thegreycow.core.privacy.params import BUILTIN_PROFILES
from thegreycow.wallet_file import WalletFile, load, parse_profiles, save, validate

EMPTY = Wallet(founders={}, transactions=())


def kyc_and_f2f() -> tuple[Wallet, str, str]:
    a = add_deposit(EMPTY, 300_000, FounderClass.KYC, "Kraken")
    b = add_deposit(a.wallet, 200_000, FounderClass.F2F_ANON)
    return b.wallet, a.outputs[0], b.outputs[0]


def test_deposits_get_founders_and_fresh_ids() -> None:
    wallet, kyc, f2f = kyc_and_f2f()
    assert (kyc, f2f) == ("d1:0", "d2:0")
    assert {f.cls for f in wallet.founders.values()} == {
        FounderClass.KYC,
        FounderClass.F2F_ANON,
    }
    unlabelled = add_deposit(wallet, 1000, None)
    assert unlabelled.wallet.outputs()[unlabelled.outputs[0]][1].founder is None
    validate(unlabelled.wallet)


def test_round_payment_and_consolidation() -> None:
    wallet, kyc, f2f = kyc_and_f2f()
    cj = add_round(
        wallet,
        [kyc],
        denomination=100_000,
        own_outputs=2,
        k=50,
        foreign_inputs=40,
        fee=500,
    )
    mixed = cj.outputs[:2]
    change = cj.outputs[2]
    tx = cj.wallet.tx(cj.tx)
    assert tx.type is TxType.COINJOIN and tx.round is not None
    assert cj.wallet.outputs()[change][1].amount == 300_000 - 200_000 - 500
    pay = add_payment(cj.wallet, [mixed[0]], 60_000, fee=200)
    assert len(pay.outputs) == 1  # the change; the payment is not ours
    # Merging a KYC coin, even mixed, with an F2F one is R1.
    standard = BUILTIN_PROFILES["standard"]
    report = evaluate_spend(pay.wallet, [mixed[1], f2f], standard)
    assert "R1" in report.rules
    merged = add_consolidation(pay.wallet, [mixed[1], f2f], fee=300)
    validate(merged.wallet)
    assert merged.wallet.outputs()[merged.outputs[0]][1].amount == 300_000 - 300


@pytest.mark.parametrize(
    ("call", "error"),
    [
        (
            lambda w, c: add_round(
                w, [c], denomination=400_000, own_outputs=1, k=10, foreign_inputs=5
            ),
            "cover",
        ),
        (
            lambda w, c: add_round(
                w, [c], denomination=100_000, own_outputs=2, k=2, foreign_inputs=5
            ),
            "k must exceed",
        ),
        (lambda w, c: add_payment(w, [c, c], 10), "twice"),
        (lambda w, c: add_payment(w, ["nope"], 10), "not an unspent"),
        (lambda w, c: add_consolidation(w, [], fee=1), "at least one"),
        (lambda w, c: add_deposit(w, 0, None), "positive"),
    ],
)
def test_bad_assumptions(call: object, error: str) -> None:
    wallet, kyc, _ = kyc_and_f2f()
    with pytest.raises(EditError, match=error):
        call(wallet, kyc)  # type: ignore[operator]


def test_an_edited_wallet_exported_loads_the_same_in_tgc_eval(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wallet, kyc, _ = kyc_and_f2f()
    cj = add_round(
        wallet, [kyc], denomination=100_000, own_outputs=2, k=50, foreign_inputs=40
    )
    edited = WalletFile(wallet=cj.wallet, profiles=parse_profiles({}))
    path = tmp_path / "edited.yaml"
    save(edited, path)
    assert load(path).wallet == cj.wallet
    coins = [cj.outputs[0], cj.outputs[1]]
    for profile in BUILTIN_PROFILES:
        capsys.readouterr()
        main(
            [
                "eval",
                str(path),
                "--coins",
                ",".join(coins),
                "--profile",
                profile,
                "--json",
            ]
        )
        shown = json.loads(capsys.readouterr().out)
        report = evaluate_spend(cj.wallet, coins, BUILTIN_PROFILES[profile])
        assert shown["verdict"] == report.verdict.name.lower()
        assert shown["rules"] == sorted(report.rules)
        assert shown["bits"] == pytest.approx(report.bits)
        assert shown["sats"] == pytest.approx(report.sats)


def test_founders_are_named_after_their_class() -> None:
    wallet, _, _ = kyc_and_f2f()
    again = add_deposit(wallet, 1000, FounderClass.KYC)
    assert set(again.wallet.founders) == {"KYC-1", "F2F-anon-1", "KYC-2"}
