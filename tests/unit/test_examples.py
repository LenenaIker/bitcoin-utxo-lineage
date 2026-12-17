"""The example wallets in examples/ load and show what they promise."""

from __future__ import annotations

from pathlib import Path

from thegreycow.core.privacy.params import STANDARD, STRICT
from thegreycow.core.select.maxspend import max_spend
from thegreycow.wallet_file import load

EXAMPLES = Path(__file__).parents[2] / "examples"


def test_the_varied_wallet_differs_between_profiles() -> None:
    wallet = load(EXAMPLES / "cartera-variada.yaml").wallet
    standard = max_spend(wallet, STANDARD, 2.0).no_block
    strict = max_spend(wallet, STRICT, 2.0).no_block
    assert standard is not None and strict is not None
    assert standard.amount > strict.amount
    assert len(standard.coins) > STRICT.max_inputs >= len(strict.coins)


def test_the_full_wallet_shows_what_its_header_promises() -> None:
    from thegreycow.core.cuts.cutplan import max_without_cut, plan_cuts
    from thegreycow.core.cuts.cuts import CutQuality, CutState, statuses
    from thegreycow.core.privacy.evaluate import evaluate_spend
    from thegreycow.core.rules.findings import RuleId

    wallet = load(EXAMPLES / "cartera-completa.yaml").wallet
    cuts = statuses(wallet)
    assert cuts["c1"].quality is CutQuality.STRONG
    assert cuts["c2"].quality is CutQuality.WEAK
    assert cuts["c3"].state is CutState.OPEN
    assert wallet.waiting_confirmation() == ["d18:0"]

    def rules(*coins: str) -> set[RuleId]:
        return set(evaluate_spend(wallet, coins, STANDARD).rules)

    assert not rules("cj6:0")
    assert RuleId.R4 in rules("cj6:0", "cj6:1")
    assert RuleId.R4 in rules("cj6:0", "r2:0")  # the weak cut kept the sister
    assert RuleId.R4 not in rules("cj6:0", "r1:0")  # the strong one did not
    assert rules("p2:1") == {RuleId.R0}
    assert not rules("pj1:0")

    planned = wallet.settings.planned_payment
    assert planned is not None
    assert max_without_cut(wallet, STANDARD, 2.0) < planned
    assert len(plan_cuts(wallet, STANDARD, planned, 2.0)) == 2


def test_the_mature_wallet_shows_what_its_header_promises() -> None:
    from thegreycow.core.cuts.cuts import CutQuality, statuses
    from thegreycow.core.model.domain import Group
    from thegreycow.core.model.genome import genome
    from thegreycow.core.privacy.evaluate import evaluate_spend
    from thegreycow.core.rules.findings import RuleId

    wallet = load(EXAMPLES / "mature-wallet.yaml").wallet
    assert len(wallet.unspent()) >= 30
    assert statuses(wallet)["c1"].quality is CutQuality.STRONG
    assert wallet.waiting_confirmation() == ["k8:0"]
    assert set(wallet.revealed["public-pool"]) == {"m1:0"}

    def rules(*coins: str) -> set[RuleId]:
        return set(evaluate_spend(wallet, coins, STANDARD).rules)

    def providers(coin: str) -> set[str]:
        g = genome(wallet, coin, STANDARD)
        return {
            wallet.founders[f].provider or wallet.founders[f].cls.value
            for f in g.founders
        }

    # The year 1 consolidation still joins Kraken and Bisq after its round.
    assert {"Kraken", "Bisq"} <= providers("cj2:0")
    # Paying Luis with cash and Kraken left an identified change.
    assert genome(wallet, "w1:1", STANDARD).group is Group.IDENTIFIED
    assert RuleId.R4 in rules("cj7:0", "cj7:1")  # sisters
    assert RuleId.R0 in rules("p2:1")  # undeclared recipient
    assert not rules("pj1:0")
