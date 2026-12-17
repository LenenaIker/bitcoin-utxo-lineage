"""Coin selection.

``Coste(S) = P_bit * bits(S) + comision(S) + coste_cambio(S)``, in sats.

1. Prefilter: coins that block alone (R0, R3) and pairs that block (R1, R2)
   are left out before searching.
2. Branch and bound over subsets of up to ``max_inputs`` coins
   (``search.branch_and_bound``), for wallets with up to ``ga_threshold``
   candidates. Its bound uses that adding a coin never lowers the privacy
   cost (an invariant of the engine, tested in tests/properties).
3. Every candidate that reaches the amount is evaluated exactly with
   ``evaluate_spend``, change included; a combination that blocks is never
   proposed.
4. Larger wallets use the genetic algorithm (``genetic.search``). So does a
   branch and bound that spends ``BNB_BUDGET`` evaluations without
   finishing: the genetic search then runs on the same candidates and the
   best of both is kept (method ``bnb+ga``). The genetic search starts from
   two greedy sets (``search.greedy``): without a Block and below Aviso
   fuerte.

Unconfirmed coins: what others
sent and anything with a foreign input wait for a confirmation and are
never used (``Wallet.waiting_confirmation``). The first search uses only
confirmed coins; only if it finds nothing, a second one adds our own
unconfirmed change, and its proposals mark it.

The result holds the best three combinations with their cost broken down.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field

from thegreycow.core.model.domain import Wallet
from thegreycow.core.presentation.explain import DEFAULT_LANG
from thegreycow.core.privacy.params import Profile
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.rules.findings import Immature
from thegreycow.core.select import genetic, search
from thegreycow.core.select.evaluator import Evaluator, Proposal, SpendRequest
from thegreycow.core.select.search import pair_matrix

__all__ = [
    "BNB_BUDGET",
    "DEFAULT_GA_THRESHOLD",
    "DEFAULT_TOP",
    "Evaluator",
    "Proposal",
    "Selection",
    "SelectionError",
    "SpendRequest",
    "pair_matrix",
    "select_coins",
]

DEFAULT_TOP = 3
DEFAULT_GA_THRESHOLD = 25
"""Above this many candidate coins the genetic algorithm takes over."""
BNB_BUDGET = 10_000
"""Exact evaluations a branch and bound may spend before the genetic search
takes over. Below ``DEFAULT_GA_THRESHOLD`` candidates the bound usually
prunes early, but not always: with 25 coins and ``max_inputs`` 8 there are
1.7 million sets, and when no set can fill an answer the bound never
tightens (the usage simulator ran out of memory there, Session 17)."""


class SelectionError(ValueError):
    """A request the Selector cannot take, such as an amount that is not positive."""

    pass


@dataclass(frozen=True)
class Selection:
    """What the Selector found: the best proposals, and the coins it left out
    and why."""

    proposals: tuple[Proposal, ...]
    excluded: dict[str, frozenset[str]] = field(default_factory=dict)
    """Coins left out because they block alone, with the blocking rules."""
    rounds_left: dict[str, int] = field(default_factory=dict)
    """For coins left out by R3: rounds they still need to mature."""
    left_out: tuple[str, ...] = ()
    """Spendable coins the user asked the selector not to use."""
    waiting: tuple[str, ...] = ()
    """Coins left out until they confirm (received from others or from a
    transaction with foreign inputs); a coin also in ``left_out`` is only
    there."""
    waiting_could_pay: int | None = None
    """With no proposal: the sats waiting for a confirmation, when with them
    there would be one."""
    method: str = "bnb"
    evaluated: int = 0
    """Exact evaluations made (for tests and diagnostics)."""


def select_coins(
    wallet: Wallet,
    profile: Profile,
    request: SpendRequest,
    *,
    top: int = DEFAULT_TOP,
    ga_threshold: int = DEFAULT_GA_THRESHOLD,
    seed: int = 0,
    lang: str = DEFAULT_LANG,
    exclude: Collection[str] = (),
) -> Selection:
    """The best ``top`` combinations for ``request``. Coins in ``exclude``
    are never used; those that are
    not spendable coins of the wallet are ignored."""
    if request.amount <= 0:
        raise SelectionError("the amount must be positive")
    ev = Evaluator(wallet, profile, request, lang, explain=False)
    excluded: dict[str, frozenset[str]] = {}
    rounds_left: dict[str, int] = {}
    candidates: list[str] = []
    left_out = tuple(sorted(set(exclude) & set(ev.amounts)))
    pool = sorted(set(ev.amounts) - set(left_out))
    waiting = tuple(c for c in pool if c in ev.waiting)
    for coin in pool:
        if coin in ev.waiting:
            continue
        report = ev.report([coin])
        if report.verdict is Verdict.BLOCK:
            excluded[coin] = report.rules
            for finding in report.findings:
                if isinstance(finding.data, Immature) and finding.data.rounds_left:
                    rounds_left[coin] = finding.data.rounds_left
        else:
            candidates.append(coin)

    def ga(coins: list[str]) -> list[Proposal]:
        seeds = [
            s
            for below in (Verdict.STRONG_WARNING, Verdict.BLOCK)
            if (s := search.greedy(ev, coins, profile.max_inputs, below))
        ]
        return genetic.search(ev, coins, profile.max_inputs, top, seed, seeds)

    def run(coins: list[str]) -> tuple[list[Proposal], str]:
        if len(coins) <= ga_threshold:
            try:
                found = search.branch_and_bound(
                    ev, coins, profile.max_inputs, top, budget=BNB_BUDGET
                )
            except search.Exhausted as stop:
                return search.merge(stop.best, ga(coins), top), "bnb+ga"
            return found, "bnb"
        return ga(coins), "ga"

    confirmed = [c for c in candidates if c not in ev.unconfirmed]
    proposals, method = run(confirmed)
    if not proposals and len(confirmed) < len(candidates):
        proposals, method = run(candidates)
    could_pay = None
    if not proposals and waiting:
        extra = [c for c in waiting if ev.report([c]).verdict is not Verdict.BLOCK]
        if extra and run(candidates + extra)[0]:
            could_pay = sum(ev.amounts[c] for c in waiting)
    return Selection(
        proposals=tuple(ev.explained(p) for p in proposals),
        excluded=excluded,
        rounds_left=rounds_left,
        left_out=left_out,
        waiting=waiting,
        waiting_could_pay=could_pay,
        method=method,
        evaluated=ev.evaluations,
    )
