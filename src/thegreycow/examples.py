"""Scenario files: the examples of the demo and the fixtures of the tests.

A scenario file is a wallet file (see ``thegreycow.wallet_file``) plus:

- ``scenario`` and ``title``: id and name of the example or fixture.
- ``cases``: what to evaluate and the expected result per profile.
- ``remix`` items inside ``transactions``: shorthand that expands into a
  chain of single-input coinjoins (see ``_expand_remix``).

The files live in ``tests/scenarios`` and the wheel ships them as
``thegreycow/examples``. Periphery: it reads YAML files.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml

from thegreycow.wallet_file import WalletFile, WalletFileError, parse

EXPECTED_KEYS = {
    "verdict",
    "rules",
    "absent_rules",
    "bits",
    "sats",
    "explanation",
    "anonset",
    "wasabi_anonset",
    "blind_hops",
    "toxic",
    "rounds_left",
    "remix_cost_warning",
    "group",
    "founders",
}

VERDICTS = {"permit", "info", "warning", "strong_warning", "recommendation", "block"}


class CaseKind(StrEnum):
    SPEND = "spend"
    COINJOIN = "coinjoin"
    GENOME = "genome"


@dataclass(frozen=True)
class Case:
    name: str
    kind: CaseKind
    coins: tuple[str, ...]
    height: int | None
    destination: str | None
    expected: Mapping[str, Mapping[str, Any]]
    """Expected result by profile name."""


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    path: Path
    wallet_file: WalletFile
    cases: tuple[Case, ...]


def example_dir() -> Path:
    """The scenario files: shipped in the wheel as ``thegreycow/examples``;
    in a source checkout they are the test fixtures in ``tests/scenarios``."""
    shipped = Path(__file__).parent / "examples"
    if shipped.is_dir():
        return shipped
    return Path(__file__).parents[2] / "tests" / "scenarios"


def load_all(directory: Path | None = None) -> list[Scenario]:
    base = example_dir() if directory is None else directory
    return [load_scenario(p) for p in sorted(base.glob("*.yaml"))]


def is_scenario_file(path: str | Path) -> bool:
    """A YAML file with the ``scenario`` key (a wallet file has none)."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except (OSError, yaml.YAMLError):
        return False
    return isinstance(data, dict) and "scenario" in data


def load_scenario(path: Path) -> Scenario:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise WalletFileError(f"{path.name}: must be a mapping")
    sid = data.pop("scenario")
    title = data.pop("title")
    raw_cases = data.pop("cases")
    data["transactions"] = _expand(data.get("transactions", []))
    wallet_file = parse(data)
    cases = tuple(_parse_case(c, wallet_file, path.name) for c in raw_cases)
    if not cases:
        raise WalletFileError(f"{path.name}: no cases")
    return Scenario(
        id=sid, title=title, path=path, wallet_file=wallet_file, cases=cases
    )


def _expand(items: list[Any]) -> list[Any]:
    result: list[Any] = []
    for item in items:
        if isinstance(item, dict) and "remix" in item:
            result.extend(_expand_remix(item["remix"]))
        else:
            result.append(item)
    return result


def _expand_remix(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Chain of ``rounds`` coinjoins starting from coin ``from``.

    Each round has ``k`` equal outputs of ``denomination`` and
    ``foreign_inputs`` foreign inputs, with one own output. Intermediate coins
    are named ``<as>-m<i>``; the final coin is named ``as``. Round i (from 1)
    is at height ``start_height + i - 1`` when ``start_height`` is given.
    """
    name = spec["as"]
    den = spec["denomination"]
    rounds = spec["rounds"]
    start = spec.get("start_height")
    prev = spec["from"]
    txs: list[dict[str, Any]] = []
    for i in range(1, rounds + 1):
        out_id = name if i == rounds else f"{name}-m{i}"
        tx: dict[str, Any] = {
            "id": f"{name}-cj{i}",
            "type": "coinjoin",
            "k": {den: spec["k"]},
            "foreign_inputs": spec["foreign_inputs"],
            "inputs": [prev],
            "outputs": [{"id": out_id, "amount": den, "own": True}],
        }
        if "k_pair" in spec:
            tx["k_pair"] = {den: spec["k_pair"]}
        if i == 1 and "foreign_from" in spec:
            tx["foreign_from"] = spec["foreign_from"]
        if start is not None:
            tx["height"] = start + i - 1
        txs.append(tx)
        prev = out_id
    return txs


def _parse_case(raw: Mapping[str, Any], wf: WalletFile, where: str) -> Case:
    name = raw["name"]
    kinds = [k for k in CaseKind if k.value in raw]
    if len(kinds) != 1:
        raise WalletFileError(f"{where}/{name}: exactly one of spend, coinjoin, genome")
    kind = kinds[0]
    body = raw[kind.value]
    if kind is CaseKind.GENOME:
        coins: tuple[str, ...] = (body["coin"],)
    else:
        coins = tuple(body["coins"])
    # A genome can be asked for any own coin; spends need unspent coins.
    allowed = (
        {o.id for _, o in wf.wallet.outputs().values() if o.own}
        if kind is CaseKind.GENOME
        else set(wf.wallet.unspent())
    )
    for coin in coins:
        if coin not in allowed:
            raise WalletFileError(f"{where}/{name}: {coin} is not a usable own coin")

    expected = raw["expected"]
    for profile, exp in expected.items():
        if profile not in wf.profiles:
            raise WalletFileError(f"{where}/{name}: unknown profile {profile}")
        unknown = set(exp) - EXPECTED_KEYS
        if unknown:
            raise WalletFileError(f"{where}/{name}: unknown expected keys {unknown}")
        if "verdict" in exp and exp["verdict"] not in VERDICTS:
            raise WalletFileError(f"{where}/{name}: bad verdict {exp['verdict']}")
        if kind is CaseKind.GENOME and "verdict" in exp:
            raise WalletFileError(f"{where}/{name}: genome cases have no verdict")

    return Case(
        name=name,
        kind=kind,
        coins=coins,
        height=body.get("height") if isinstance(body, dict) else None,
        destination=body.get("to") if isinstance(body, dict) else None,
        expected=expected,
    )
