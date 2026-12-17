"""Exact evaluation of coin sets for one spend request, shared by the
Selector's searches (``search``, ``genetic``), the maximums (``maxspend``)
and the pockets (``pockets``)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from thegreycow.core.model.domain import Wallet
from thegreycow.core.presentation.explain import DEFAULT_LANG
from thegreycow.core.privacy.anonset import AnonsetEngine
from thegreycow.core.privacy.evaluate import Report, evaluate_spend
from thegreycow.core.privacy.params import Profile
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.select.fees import (
    DEFAULT_LONG_TERM_FEERATE,
    FeeError,
    FeePlan,
    ScriptType,
    change_type,
    fee_for,
    plan,
    script_type,
    tx_weight,
)

WORK_PER_EVALUATION = 2
"""What an evaluation costs beyond its coins, in coins (``Evaluator.work``)."""


@dataclass(frozen=True)
class SpendRequest:
    """What to pay: amount, feerate and destination, and the height that enables R9."""

    amount: int
    feerate: float
    """sat/vB."""
    destination: str | None = None
    height: int | None = None
    change_types: tuple[ScriptType, ...] = (ScriptType.P2WPKH,)
    """Script types of the wallet's descriptors, in order (see ``change_type``)."""


@dataclass(frozen=True)
class Proposal:
    """One combination of coins for a spend, with its report and fees; ``total`` is
    ``Coste(S)``."""

    coins: tuple[str, ...]
    report: Report
    fees: FeePlan
    unconfirmed: tuple[str, ...] = ()
    """Own unconfirmed change it spends (only from the second search)."""

    @property
    def privacy_sats(self) -> float:
        return self.report.sats

    @property
    def total(self) -> float:
        """Coste(S) in sats."""
        return self.report.sats + self.fees.total

    def key(self) -> tuple[float, int, tuple[str, ...]]:
        return (round(self.total, 6), len(self.coins), self.coins)


class Evaluator:
    """Exact, memoized evaluation of coin sets for one spend request."""

    def __init__(
        self,
        wallet: Wallet,
        profile: Profile,
        request: SpendRequest,
        lang: str = DEFAULT_LANG,
        *,
        explain: bool = True,
    ) -> None:
        self.wallet = wallet
        self.explain = explain
        """Whether ``report`` writes the sentences; without them,
        ``explained`` adds them to the proposals that are kept."""
        self.profile = profile
        self.request = request
        self.lang = lang
        self.engine = AnonsetEngine.for_wallet(wallet, profile)
        outputs = wallet.outputs()
        self.amounts = {c: outputs[c][1].amount for c in wallet.unspent()}
        self.unconfirmed = frozenset(
            c
            for c in self.amounts
            if wallet.tip_height is not None and outputs[c][0].height is None
        )
        """Unspent coins whose transaction is not confirmed (only when the
        wallet knows the tip: heights are optional in wallet files)."""
        self.waiting = frozenset(wallet.waiting_confirmation())
        self.types = {c: script_type(outputs[c][1].address) for c in wallet.unspent()}
        self.payment_type = script_type(request.destination)
        ltf = wallet.settings.long_term_feerate
        self.long_term = DEFAULT_LONG_TERM_FEERATE if ltf is None else ltf
        self._reports: dict[tuple[str, ...], Report] = {}
        self.evaluations = 0
        self.work = 0
        """Coins evaluated, plus ``WORK_PER_EVALUATION`` each time: what an
        evaluation costs grows about linearly with the set (about 0.3 ms a
        coin on a year-long wallet), so budgets in work bound the time
        better than budgets in evaluations."""

    def report(self, coins: Iterable[str]) -> Report:
        key = tuple(sorted(coins))
        if key not in self._reports:
            self.evaluations += 1
            self.work += len(key) + WORK_PER_EVALUATION
            self._reports[key] = evaluate_spend(
                self.wallet,
                key,
                self.profile,
                height=self.request.height,
                destination=self.request.destination,
                engine=self.engine,
                lang=self.lang,
                explain=self.explain,
            )
        return self._reports[key]

    def explained(self, proposal: Proposal) -> Proposal:
        """``proposal`` with the sentences of its report. Not counted in
        ``evaluations``: it repeats an evaluation already made."""
        if self.explain:
            return proposal
        report = evaluate_spend(
            self.wallet,
            proposal.coins,
            self.profile,
            height=self.request.height,
            destination=self.request.destination,
            engine=self.engine,
            lang=self.lang,
        )
        return replace(proposal, report=report)

    def min_fee(self, coins: Iterable[str]) -> int:
        """Fee of these inputs and the payment alone: a bound for supersets."""
        types = [self.types[c] for c in coins]
        return fee_for(tx_weight(types, [self.payment_type]), self.request.feerate)

    def fee_plan(self, coins: Iterable[str]) -> FeePlan | None:
        key = tuple(sorted(coins))
        types = [self.types[c] for c in key]
        try:
            return plan(
                [self.amounts[c] for c in key],
                types,
                self.request.amount,
                feerate=self.request.feerate,
                payment=self.payment_type,
                change=change_type(self.payment_type, self.request.change_types, types),
                long_term_feerate=self.long_term,
            )
        except FeeError:
            return None

    def proposal(self, coins: Iterable[str]) -> Proposal | None:
        """``None`` when the coins do not pay the amount or the spend blocks."""
        key = tuple(sorted(coins))
        fees = self.fee_plan(key)
        if fees is None:
            return None
        report = self.report(key)
        if report.verdict is Verdict.BLOCK:
            return None
        unconfirmed = tuple(c for c in key if c in self.unconfirmed)
        return Proposal(coins=key, report=report, fees=fees, unconfirmed=unconfirmed)
