"""The mixing table of each profile."""

from __future__ import annotations

from itertools import combinations_with_replacement
from typing import Any

import pytest

from thegreycow.core.model.domain import Founder, FounderClass, Group, Settings
from thegreycow.core.privacy.evaluate import evaluate_spend
from thegreycow.core.privacy.params import (
    ECONOMY,
    MIX_FIELDS,
    STANDARD,
    STRICT,
    MixTreatment,
    Profile,
    adjust,
    mix_field,
    mix_treatment,
    opens_cross_group,
    pair_sensitivity,
)
from thegreycow.store import Store
from thegreycow.wallet_file import active_data, parse, parse_active

FREE, COST, BLOCK = MixTreatment.FREE, MixTreatment.COST, MixTreatment.BLOCK


@pytest.mark.parametrize(
    ("profile", "table"),
    [
        (STRICT, (COST, COST, COST, BLOCK)),
        (STANDARD, (FREE, FREE, FREE, BLOCK)),
        (ECONOMY, (FREE, FREE, FREE, FREE)),
    ],
)
def test_builtin_tables(profile: Profile, table: tuple[MixTreatment, ...]) -> None:
    assert tuple(getattr(profile, f) for f in MIX_FIELDS) == table


def test_the_identified_group_with_another_is_not_a_setting() -> None:
    assert mix_field(Group.IDENTIFIED, Group.UNTRACED) is None
    assert mix_field(Group.IDENTIFIED, Group.FINANCIAL_TRAIL) is None
    assert mix_treatment(ECONOMY, Group.IDENTIFIED, Group.UNTRACED) is None
    assert mix_field(Group.UNTRACED, Group.FINANCIAL_TRAIL) == "mix_trail_untraced"
    assert mix_field(Group.IDENTIFIED, Group.IDENTIFIED) == "mix_identified"


def test_only_economy_opens_the_cross_group_pair() -> None:
    assert opens_cross_group(ECONOMY)
    assert not opens_cross_group(STANDARD)
    assert not opens_cross_group(STRICT)


def founders() -> list[Founder]:
    return [
        Founder(id=f"{cls.value}-{p}", cls=cls, provider=p)
        for cls in FounderClass
        for p in ("A", "B")
    ]


def test_maximum_privacy_keeps_the_model() -> None:
    """With Máxima privacidad every pair costs what the model says, as in
    the v0.4 (which had no table)."""
    settings = Settings()
    for f, g in combinations_with_replacement(founders(), 2):
        assert pair_sensitivity(f, g, settings, STRICT) == pair_sensitivity(
            f, g, settings
        )


def test_a_free_pair_costs_nothing_and_the_others_keep_the_model() -> None:
    settings = Settings()
    for f, g in combinations_with_replacement(founders(), 2):
        groups = (Group(_group(f)), Group(_group(g)))
        treatment = mix_treatment(STANDARD, *groups)
        free = treatment is FREE and FounderClass.REV not in (f.cls, g.cls)
        expected = 0.0 if free else pair_sensitivity(f, g, settings)
        assert pair_sensitivity(f, g, settings, STANDARD) == expected


def test_the_table_never_frees_a_revelation() -> None:
    """A revelation is another observer ("Monedas reveladas, detalles",
    point 3): with any other class it costs the most, with another
    revelation as two founders of one class, in every profile."""
    settings = Settings()
    rev = Founder(id="rev:a", cls=FounderClass.REV, provider="a")
    other = Founder(id="rev:b", cls=FounderClass.REV, provider="b")
    for profile in (STRICT, STANDARD, ECONOMY, None):
        for cls in FounderClass:
            if cls is FounderClass.REV:
                continue
            f = Founder(id=cls.value, cls=cls, provider="a")
            assert pair_sensitivity(rev, f, settings, profile) == 1.0
        assert pair_sensitivity(rev, other, settings, profile) == 0.5


def _group(f: Founder) -> int:
    from thegreycow.core.privacy.params import DEFAULT_GROUPS

    return int(DEFAULT_GROUPS[f.cls])


def wallet(*classes: str, merged: bool = False) -> Any:
    """Two deposits, optionally merged before into one coin."""
    data: dict[str, Any] = {
        "founders": [
            {"id": f"F{i}", "class": cls, "provider": f"P{i}"}
            for i, cls in enumerate(classes)
        ],
        "transactions": [
            {
                "id": f"d{i}",
                "type": "receive",
                "outputs": [{"id": f"c{i}", "amount": 100_000, "founder": f"F{i}"}],
            }
            for i in range(len(classes))
        ],
    }
    if merged:
        data["transactions"].append(
            {
                "id": "join",
                "type": "normal",
                "inputs": [f"c{i}" for i in range(len(classes))],
                "outputs": [
                    {"id": "pay", "amount": 50_000, "own": False},
                    {"id": "back", "amount": 149_000},
                ],
            }
        )
    return parse(data).wallet


@pytest.mark.parametrize(
    ("field", "classes"),
    [
        ("mix_identified", ("KYC", "ID")),
        ("mix_trail", ("P2P-trace", "P2P-trace")),
        ("mix_untraced", ("F2F-anon", "MIN")),
    ],
)
def test_a_blocked_entry_blocks_a_first_link(
    field: str, classes: tuple[str, ...]
) -> None:
    w = wallet(*classes)
    for base in (STANDARD, ECONOMY, STRICT):
        report = evaluate_spend(w, ["c0", "c1"], adjust(base, {field: BLOCK}))
        assert report.verdict.name == "BLOCK"
        assert "R1" in report.rules


def test_founders_already_together_are_not_blocked() -> None:
    """The change of a payment that merged them carries both founders: the
    link is already made, so spending it is not a new merge."""
    w = wallet("F2F-anon", "F2F-known", merged=True)
    report = evaluate_spend(w, ["back"], adjust(STANDARD, {"mix_untraced": BLOCK}))
    assert "R1" not in report.rules


def test_a_free_cross_pair_warns_of_the_bank_trail() -> None:
    w = wallet("P2P-trace", "F2F-anon")
    report = evaluate_spend(w, ["c0", "c1"], ECONOMY)
    assert report.verdict.name == "INFO"
    assert report.bits == 0
    assert any("rastro bancario" in e for e in report.explanations)


def test_the_cross_pair_at_a_cost_is_a_strong_warning() -> None:
    w = wallet("P2P-trace", "F2F-anon")
    prof = adjust(STANDARD, {"mix_trail_untraced": COST})
    report = evaluate_spend(w, ["c0", "c1"], prof)
    assert report.verdict.name == "STRONG_WARNING"
    assert report.bits == pytest.approx(10.0)


# Data


def test_the_table_is_stored_with_the_profile() -> None:
    prof = adjust(STANDARD, {"mix_untraced": COST, "mix_trail_untraced": FREE})
    assert active_data(prof) == {
        "base": "standard",
        "mix_untraced": "cost",
        "mix_trail_untraced": "free",
    }
    assert parse_active(active_data(prof)) == prof
    with Store(":memory:") as store:
        store.set_active_profile(prof)
        assert store.active_profile() == prof


def test_a_v04_profile_gets_its_base_table() -> None:
    prof = parse_active({"base": "strict", "a_min": 60})
    assert tuple(getattr(prof, f) for f in MIX_FIELDS) == (COST, COST, COST, BLOCK)
    assert parse_active("economy") == ECONOMY


def test_an_unknown_treatment_is_refused() -> None:
    with pytest.raises(ValueError):
        adjust(STANDARD, {"mix_untraced": "nothing"})


def test_setting_the_table_back_selects_the_profile() -> None:
    changed = adjust(STANDARD, {"mix_untraced": COST})
    assert adjust(changed, {"mix_untraced": FREE}) == STANDARD
    every = {f: getattr(ECONOMY, f) for f in MIX_FIELDS}
    every.update(a_min=5, p_bit=500, max_inputs=20, solo_wait_blocks=None)
    assert adjust(STANDARD, every) == ECONOMY


# Texts (walkthrough of the v0.5)


def test_a_free_cross_pair_names_the_coins_it_ties() -> None:
    w = wallet("P2P-trace", "F2F-anon", "F2F-known")
    report = evaluate_spend(w, ["c0", "c1"], ECONOMY)
    line = next(e for e in report.explanations if "rastro bancario" in e)
    assert "c1 (100.000 sats) queda atada" in line
    assert "c0" not in line.split("pero")[1]
    report = evaluate_spend(w, ["c0", "c1", "c2"], ECONOMY)
    line = next(e for e in report.explanations if "rastro bancario" in e)
    assert "c1 (100.000 sats) y c2 (100.000 sats) quedan atadas" in line


def test_several_pairs_list_each_origin_once() -> None:
    from thegreycow.core.presentation.explain import pair_names

    data = {
        "founders": [
            {"id": "K1", "class": "KYC", "provider": "Kraken"},
            {"id": "K2", "class": "KYC", "provider": "Kraken"},
            {"id": "B1", "class": "KYC", "provider": "Bitstamp"},
        ],
        "transactions": [],
    }
    w = parse(data).wallet
    assert pair_names([("K1", "B1")], w, "es") == "Kraken y Bitstamp"
    assert pair_names([("K1", "K2")], w, "es") == "Kraken (dos depósitos distintos)"
    assert (
        pair_names([("K1", "B1"), ("B1", "K2"), ("K1", "K2")], w, "es")
        == "3 orígenes: Kraken (dos depósitos distintos) y Bitstamp"
    )


def test_a_same_group_block_is_explained_for_a_coinjoin() -> None:
    """With the identified pair blocked by the table, registering two KYC
    coins together is R1 "same group"; its sentence used to read a "groups"
    key that this finding does not have."""
    from thegreycow.core.privacy.evaluate import evaluate_coinjoin

    data = {
        "founders": [
            {"id": "K1", "class": "KYC", "provider": "Kraken"},
            {"id": "K2", "class": "KYC", "provider": "Bitstamp"},
        ],
        "transactions": [
            {
                "id": "d1",
                "type": "receive",
                "outputs": [{"id": "a", "amount": 100_000, "founder": "K1"}],
            },
            {
                "id": "d2",
                "type": "receive",
                "outputs": [{"id": "b", "amount": 100_000, "founder": "K2"}],
            },
        ],
    }
    wallet = parse(data).wallet
    blocked = adjust(STANDARD, {"mix_identified": BLOCK})
    report = evaluate_coinjoin(wallet, ["a", "b"], blocked, lang="en")
    assert report.rules == {"R1"}
    assert "registering these coins in the same round links" in report.explanations[0]
