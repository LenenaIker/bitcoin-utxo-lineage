from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from scenario_loader import load_all

from thegreycow.core.model.domain import FounderClass, Group, TxType
from thegreycow.core.privacy.params import STANDARD
from thegreycow.wallet_file import WalletFileError, parse

EXPECTED_SCENARIOS = {f"E{i:02d}" for i in (*range(1, 30), *range(31, 41))} | {
    "E04b",
    "E06b",
}


def base() -> dict[str, Any]:
    return {
        "founders": [{"id": "K1", "class": "KYC", "provider": "Kraken"}],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [{"id": "u1", "amount": 200500, "founder": "K1"}],
            },
            {
                "id": "cj1",
                "type": "coinjoin",
                "k": {100000: 100},
                "k_pair": {100000: 10},
                "foreign_inputs": 95,
                "inputs": ["u1"],
                "outputs": [
                    {"id": "m1", "amount": 100000},
                    {"id": "m2", "amount": 100000},
                ],
            },
        ],
    }


def test_all_scenarios_load() -> None:
    scenarios = load_all()
    assert {s.id for s in scenarios} == EXPECTED_SCENARIOS
    assert all(s.cases for s in scenarios)


def test_parse_valid_wallet() -> None:
    wf = parse(base())
    wallet = wf.wallet
    assert wallet.founders["K1"].cls is FounderClass.KYC
    cj = wallet.transactions[1]
    assert cj.type is TxType.COINJOIN
    assert cj.round is not None
    assert cj.round.k == {100000: 100}
    assert sorted(wallet.unspent()) == ["m1", "m2"]
    assert wf.profiles["standard"] == STANDARD


def test_group_override_and_custom_profile() -> None:
    data = base()
    data["settings"] = {"groups": {"P2P-trace": 2}, "remix_fee_per_round": 300}
    data["profiles"] = {"custom": {"base": "strict", "r1_permissive": True}}
    wf = parse(data)
    assert wf.wallet.settings.group_overrides == {
        FounderClass.P2P_TRACE: Group.IDENTIFIED
    }
    custom = wf.profiles["custom"]
    assert custom.r1_permissive
    assert custom.a_min == 50


def _mutate(path: list[Any], value: Any) -> dict[str, Any]:
    data = base()
    target: Any = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return data


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (_mutate(["founders", 0, "class"], "BANK"), "not one of"),
        (_mutate(["transactions", 0, "outputs", 0, "founder"], "X"), "unknown founder"),
        (_mutate(["transactions", 1, "inputs"], ["nope"]), "not an earlier own output"),
        (_mutate(["transactions", 1, "k"], {100000: 1}), "more own outputs"),
        (_mutate(["transactions", 1, "k_pair"], {100000: 200}), "k_pair of"),
        (_mutate(["transactions", 1, "k"], {5000: 10}), "without k"),
        (_mutate(["transactions", 0, "outputs", 0, "amount"], 0), "positive integer"),
        (_mutate(["transactions", 1, "outputs", 1, "id"], "m1"), "duplicate output"),
        (_mutate(["transactions", 1, "outputs", 0, "founder"], "K1"), "only receive"),
        (_mutate(["profiles"], {"custom": {"a_min": 1}}), "outside"),
        (_mutate(["profiles"], {"custom": {"bogus": 1}}), "unknown profile parameter"),
        (_mutate(["profiles"], {"standard": {}}), "builtin"),
    ],
)
def test_invalid_wallets(data: dict[str, Any], message: str) -> None:
    with pytest.raises(WalletFileError, match=message):
        parse(data)


def test_double_spend_rejected() -> None:
    data = base()
    data["transactions"].append(
        {
            "id": "tx2",
            "type": "normal",
            "inputs": ["u1"],
            "outputs": [{"id": "x", "amount": 1000}],
        }
    )
    with pytest.raises(WalletFileError, match="already spent"):
        parse(data)


def test_normal_tx_cannot_create_sats() -> None:
    data = base()
    data["transactions"].append(
        {
            "id": "tx2",
            "type": "normal",
            "inputs": ["m1"],
            "outputs": [{"id": "x", "amount": 100001}],
        }
    )
    with pytest.raises(WalletFileError, match="outputs exceed inputs"):
        parse(data)


def test_coinjoin_needs_own_output_at_a_denomination() -> None:
    data = base()
    del data["transactions"][1]["k_pair"]
    data["transactions"][1]["k"] = {5000: 10}
    with pytest.raises(WalletFileError, match="no own output at any"):
        parse(data)


def test_round_fields_only_on_coinjoin() -> None:
    data = base()
    data["transactions"][0]["k"] = {100000: 10}
    with pytest.raises(WalletFileError, match="only allowed on coinjoins"):
        parse(data)


# v0.2: real positions and the chain tip


def test_vout_and_tip_height() -> None:
    wf = parse(
        {
            "tip_height": 300,
            "transactions": [
                {
                    "id": "d1",
                    "type": "receive",
                    "outputs": [{"id": "u1", "amount": 1000, "vout": 3}],
                }
            ],
        }
    )
    assert wf.wallet.tip_height == 300
    assert wf.wallet.transactions[0].outputs[0].vout == 3


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"tip_height": -1}, "tip_height"),
        (
            {
                "transactions": [
                    {
                        "id": "d1",
                        "type": "receive",
                        "outputs": [{"id": "u1", "amount": 1, "vout": "x"}],
                    }
                ]
            },
            "vout must be",
        ),
        (
            {
                "transactions": [
                    {
                        "id": "d1",
                        "type": "receive",
                        "outputs": [
                            {"id": "u1", "amount": 1, "vout": 0},
                            {"id": "u2", "amount": 1, "vout": 0},
                        ],
                    }
                ]
            },
            "duplicate vout",
        ),
    ],
)
def test_bad_vout_or_tip(data: dict[str, object], error: str) -> None:
    with pytest.raises(WalletFileError, match=error):
        parse(data)


def test_every_scenario_survives_a_yaml_round_trip(tmp_path: Path) -> None:
    from thegreycow.wallet_file import dumps, load, save

    for sc in load_all():
        wf = sc.wallet_file
        again = parse(yaml.safe_load(dumps(wf)))
        assert again.wallet == wf.wallet, sc.id
        assert dict(again.profiles) == dict(wf.profiles), sc.id
        path = tmp_path / f"{sc.id}.yaml"
        save(wf, path)
        assert load(path).wallet == wf.wallet
