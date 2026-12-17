"""The cut planner and the checks on what goes into a cut."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from thegreycow.core.cuts.cutplan import (
    families,
    max_with_cut,
    max_without_cut,
    payment_fee,
    plan_cut,
    plan_cuts,
)
from thegreycow.core.model.domain import Cut, CutKind
from thegreycow.core.privacy.evaluate import evaluate_cut
from thegreycow.core.privacy.params import STANDARD
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.wallet_file import parse


def two_rounds(extra: list[dict[str, Any]] | None = None, **kw: Any) -> Any:
    """K1 mixed in cj1 into four sisters of 100 000 and P1 (P2P) mixed in
    cj2 into two of 100 000."""
    data: dict[str, Any] = {
        "founders": [
            {"id": "K1", "class": "KYC", "provider": "Kraken"},
            {"id": "P1", "class": "P2P-trace"},
        ],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "height": 100,
                "outputs": [{"id": "u1", "amount": 401000, "founder": "K1"}],
            },
            {
                "id": "cj1",
                "type": "coinjoin",
                "height": 110,
                "k": {100000: 100},
                "foreign_inputs": 95,
                "inputs": ["u1"],
                "outputs": [{"id": f"m{i}", "amount": 100000} for i in range(1, 5)],
            },
            {
                "id": "d2",
                "type": "receive",
                "height": 120,
                "outputs": [{"id": "u2", "amount": 201000, "founder": "P1"}],
            },
            {
                "id": "cj2",
                "type": "coinjoin",
                "height": 130,
                "k": {100000: 100},
                "foreign_inputs": 95,
                "inputs": ["u2"],
                "outputs": [{"id": f"p{i}", "amount": 100000} for i in range(1, 3)],
            },
            *(extra or []),
        ],
        **kw,
    }
    return parse(data).wallet


def test_families_by_share() -> None:
    fams = families(two_rounds())
    assert [(f.round, len(f.coins)) for f in fams] == [("cj1", 4), ("cj2", 2)]
    assert fams[0].share == 4 / 6


def test_the_plan_frees_the_payment_with_the_least() -> None:
    w = two_rounds()
    plan = plan_cut(w, STANDARD, 250000, 2, CutKind.FEDIMINT)
    assert plan is not None
    assert plan.verdict is not Verdict.BLOCK
    assert len(plan.coins) == 3
    assert set(plan.coins) <= {"m1", "m2", "m3", "m4"}
    assert plan.back >= 250000 + payment_fee(2)
    assert plan.cost == plan.sent - plan.back
    leg = plan.legs[0]
    assert leg.service == -(-(leg.amount - leg.mining) * 5 // 1000)


def test_the_plan_never_joins_groups() -> None:
    w = two_rounds()
    assert plan_cut(w, STANDARD, 450000, 2) is None
    plan = plan_cut(w, STANDARD, 150000, 2)
    assert plan is not None and plan.group is not None


def test_one_plan_per_group_best_first() -> None:
    w = two_rounds()
    plans = plan_cuts(w, STANDARD, 150000, 2)
    assert len(plans) == 2
    assert len({p.group for p in plans}) == 2
    assert plans[0] == plan_cut(w, STANDARD, 150000, 2)
    assert [(p.sent, len(p.legs)) for p in plans] == sorted(
        (p.sent, len(p.legs)) for p in plans
    )
    # Only the KYC coins reach 250 000.
    (only,) = plan_cuts(w, STANDARD, 250000, 2)
    assert set(only.coins) <= {"m1", "m2", "m3", "m4"}
    assert plan_cuts(w, STANDARD, 450000, 2) == []


def test_max_without_cut_is_what_a_payment_reaches() -> None:
    w = two_rounds()
    best = max_without_cut(w, STANDARD, 2)
    assert 0 < best < 400000


def test_exclusions_minimum_and_cuts_are_respected() -> None:
    w = two_rounds()
    plan = plan_cut(w, STANDARD, 150000, 2, exclude=["m1", "m2", "m3"])
    assert plan is not None and "m1" not in plan.coins
    w = two_rounds(settings={"cut_min_amount": 200000})
    assert plan_cut(w, STANDARD, 50000, 2) is None
    w = two_rounds(cuts=[{"id": "c1", "sent": ["m1", "m2", "m3"]}])
    plan = plan_cut(w, STANDARD, 150000, 2)
    assert plan is not None and not {"m1", "m2", "m3"} & set(plan.coins)


def test_max_with_cut() -> None:
    w = two_rounds()
    best = max_with_cut(w, 2)
    assert 390000 < best < 400000
    assert plan_cut(w, STANDARD, best, 2) is not None
    assert plan_cut(w, STANDARD, best + 1, 2) is None


def test_checks_on_what_goes_into_a_cut() -> None:
    w = two_rounds()
    report = evaluate_cut(w, ["m1", "p1"], STANDARD)
    assert report.verdict is Verdict.BLOCK
    assert "R1" in report.rules
    assert "grupos distintos" in " ".join(report.explanations)
    sisters = evaluate_cut(w, ["m1", "m2"], STANDARD)
    assert sisters.verdict is Verdict.WARNING
    assert sisters.rules == {"CUT_RELATED"}
    alone = evaluate_cut(w, ["m1"], STANDARD)
    assert alone.verdict is Verdict.PERMIT


def test_a_new_coin_is_checked_with_what_the_cut_already_sent() -> None:
    w = two_rounds(
        extra=[
            {
                "id": "o1",
                "type": "normal",
                "height": 200,
                "inputs": ["p1"],
                "outputs": [{"id": "s1", "amount": 99800, "own": False}],
            }
        ],
        cuts=[{"id": "c1", "sent": ["p1", "m1"]}],
    )
    report = evaluate_cut(w, ["m1"], STANDARD, cut="c1")
    assert "R1" in report.rules
    report = evaluate_cut(w, ["p2"], STANDARD, cut="c1")
    assert report.rules == {"R1", "CUT_RELATED"}  # m1 is planned in c1 too
    taken = evaluate_cut(w, ["m1"], STANDARD, cut="c2")
    assert "CUT_TAKEN" in taken.rules
    w = replace(w, cuts=(Cut("c1", sent=("p1",)),))
    report = evaluate_cut(w, ["p2"], STANDARD, cut="c1", lang="en")
    assert report.rules == {"CUT_RELATED"}
    assert "sisters or have a common ancestor" in report.explanations[0]


def test_small_and_unlabelled_coins() -> None:
    w = two_rounds(settings={"cut_min_amount": 150000})
    assert "CUT_SMALL" in evaluate_cut(w, ["m1"], STANDARD).rules
    w = two_rounds(
        extra=[
            {
                "id": "d3",
                "type": "receive",
                "height": 140,
                "outputs": [{"id": "x1", "amount": 90000}],
            }
        ]
    )
    report = evaluate_cut(w, ["x1"], STANDARD)
    assert report.verdict is Verdict.BLOCK and "R0" in report.rules
