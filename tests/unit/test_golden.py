"""Characterization of the commands that only read, and of the Selector and
the maximum, on the example wallets and the scenarios (tests/golden; see
tests/characterization.py). Generated from a6cd20a; regenerate with
``TGC_GOLDEN=update`` only for a change of output made on purpose."""

from __future__ import annotations

from pathlib import Path

import pytest
from characterization import check, dumps, run_main

from thegreycow import __version__
from thegreycow.cli import main
from thegreycow.core import BUILTIN_PROFILES, SpendRequest, max_spend, select_coins
from thegreycow.examples import CaseKind, Scenario, is_scenario_file, load_scenario
from thegreycow.wallet_file import WalletFile, load

ROOT = Path(__file__).parents[2]
EXAMPLES = sorted((ROOT / "examples").glob("*.yaml"))
SCENARIOS = sorted((ROOT / "tests" / "scenarios").glob("*.yaml"))
WALLETS = EXAMPLES + SCENARIOS
FIXED = {str(ROOT) + "/": ""}

# Every command and subcommand, in the order of tgc --help.
HELP = [
    [],
    ["init"],
    ["net"],
    ["sync"],
    ["label"],
    ["passwd"],
    ["encrypt"],
    ["demo"],
    ["gui"],
    ["coinjoin"],
    ["send"],
    ["max"],
    ["pockets"],
    ["exclusions"],
    ["eval"],
    ["genome"],
    ["profile"],
    ["roundtrip"],
    ["roundtrip", "new"],
    ["roundtrip", "plan"],
    ["roundtrip", "send"],
    ["roundtrip", "return"],
    ["roundtrip", "list"],
    ["roundtrip", "drop"],
    ["roundtrip", "config"],
    ["labels"],
    ["labels", "import"],
    ["labels", "export"],
]

OUTPUTS = (("--lang", "es"), ("--lang", "en"), ("--lang", "es", "--json"))
"""Text in both languages, and the JSON once (its fields have no language;
the texts it carries are those of the text output)."""


@pytest.fixture(autouse=True)
def fixed_width(monkeypatch: pytest.MonkeyPatch) -> None:
    """argparse wraps the help at the terminal's width."""
    monkeypatch.setenv("COLUMNS", "100")


def test_help() -> None:
    blocks = [
        run_main(main, [*cmd, "--help", *lang], FIXED)
        for cmd in HELP
        for lang in ((), ("--lang", "en"))
    ]
    # The number changes with every release; what is checked is the form.
    blocks.append(run_main(main, ["--version"], {**FIXED, __version__: "<version>"}))
    check("cli/help.txt", "".join(blocks))


def _wallet_file(path: Path) -> tuple[WalletFile, Scenario | None]:
    if is_scenario_file(path):
        scenario = load_scenario(path)
        return scenario.wallet_file, scenario
    return load(path), None


def _commands(path: Path) -> list[list[str]]:
    """What a user can ask of this wallet without changing it."""
    wf, scenario = _wallet_file(path)
    w = str(path)
    unspent = wf.wallet.unspent()
    profiles = sorted(wf.profiles)
    cmds: list[list[str]] = [["profile", w], ["roundtrip", "list", w]]
    for p in profiles:
        cmds.append(["pockets", w, "--profile", p])
        cmds.append(["max", w, "--feerate", "2", "--profile", p])
        cmds.append(["exclusions", w, "--profile", p])
    cmds.append(["exclusions", w, "--rpc", "--wasabi-wallet", "w"])
    total = sum(wf.wallet.outputs()[c][1].amount for c in unspent)
    for amount in sorted({max(total // 10, 1), max(total // 2, 1)}):
        cmds.append(["roundtrip", "plan", w, "--amount", str(amount), "--feerate", "2"])
    coins = list(unspent)
    if scenario is not None:
        for case in scenario.cases:
            if case.kind is CaseKind.GENOME and case.coins[0] not in coins:
                coins.append(case.coins[0])
    for coin in coins:
        cmds.append(["genome", w, coin])
    evals: list[list[str]] = []
    if scenario is not None:
        for case in scenario.cases:
            if case.kind is CaseKind.GENOME:
                continue
            extra = ["--coinjoin"] if case.kind is CaseKind.COINJOIN else []
            if case.height is not None:
                extra += ["--height", str(case.height)]
            if case.destination is not None:
                extra += ["--to", case.destination]
            for p in sorted(case.expected):
                coins_arg = ",".join(case.coins)
                evals.append(["eval", w, "--coins", coins_arg, "--profile", p, *extra])
    else:
        # Each coin alone. Merges are covered by the scenarios and by
        # tests/properties; pairs here doubled the time of these wallets.
        for coin in unspent:
            for p in profiles:
                evals.append(["eval", w, "--coins", coin, "--profile", p])
    return cmds + evals


@pytest.mark.parametrize("path", WALLETS, ids=lambda p: p.stem)
def test_read_only_commands(path: Path) -> None:
    blocks = [
        run_main(main, [*cmd, *opts], FIXED)
        for cmd in _commands(path)
        for opts in OUTPUTS
    ]
    check(f"cli/{path.stem}.txt", "".join(blocks))


@pytest.mark.parametrize("path", WALLETS, ids=lambda p: p.stem)
def test_selector_and_maximum(path: Path) -> None:
    """``select_coins`` and ``max_spend`` with every built-in profile, as the
    core returns them."""
    wf, _ = _wallet_file(path)
    wallet = wf.wallet
    total = sum(wallet.outputs()[c][1].amount for c in wallet.unspent())
    results = []
    for name, profile in BUILTIN_PROFILES.items():
        for feerate in (2.0, 20.0):
            results.append(
                {
                    "profile": name,
                    "feerate": feerate,
                    "max": max_spend(wallet, profile, feerate),
                }
            )
            for share in (10, 50, 90):
                amount = total * share // 100
                if amount <= 0:
                    continue
                request = SpendRequest(amount=amount, feerate=feerate)
                results.append(
                    {
                        "profile": name,
                        "feerate": feerate,
                        "amount": amount,
                        "selection": select_coins(wallet, profile, request),
                    }
                )
    check(f"core/{path.stem}.json", dumps(results))
