"""The sisters setting of each profile."""

from __future__ import annotations

import pytest
from scenario_loader import load_all

from thegreycow.core.model.domain import Wallet
from thegreycow.core.presentation.text import profile_lines
from thegreycow.core.privacy.evaluate import evaluate_spend
from thegreycow.core.privacy.params import (
    ECONOMY,
    STANDARD,
    STRICT,
    SisterTreatment,
    adjust,
    sisters_block,
)
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.store import Store
from thegreycow.wallet_file import active_data, parse_active

WARN, BLOCK = SisterTreatment.WARN, SisterTreatment.BLOCK


def scenario(name: str) -> Wallet:
    return next(s for s in load_all() if s.id == name).wallet_file.wallet


def test_builtin_values() -> None:
    assert STRICT.sisters is BLOCK
    assert STANDARD.sisters is WARN
    assert ECONOMY.sisters is WARN
    assert sisters_block(STRICT)
    assert not sisters_block(STANDARD)


def test_the_setting_is_stored_with_the_profile() -> None:
    prof = adjust(STANDARD, {"sisters": "block"})
    assert prof.sisters is BLOCK
    assert active_data(prof) == {"base": "standard", "sisters": "block"}
    assert parse_active(active_data(prof)) == prof
    with Store(":memory:") as store:
        store.set_active_profile(prof)
        assert store.active_profile() == prof


def test_a_v05_profile_gets_its_base_value() -> None:
    assert parse_active({"base": "strict", "mix_untraced": "free"}).sisters is BLOCK
    assert parse_active({"base": "standard", "a_min": 30}).sisters is WARN
    assert parse_active("economy") == ECONOMY


def test_an_unknown_value_is_refused() -> None:
    with pytest.raises(ValueError):
        adjust(STANDARD, {"sisters": "free"})


def test_setting_it_back_selects_the_profile() -> None:
    changed = adjust(STRICT, {"sisters": WARN})
    assert changed != STRICT
    assert adjust(changed, {"sisters": BLOCK}) == STRICT


@pytest.mark.parametrize(("name", "rule"), [("E03", "R4"), ("E05", "R8")])
def test_block_blocks_with_the_same_bits(name: str, rule: str) -> None:
    w = scenario(name)
    warn = evaluate_spend(w, ["m1", "m2"], STANDARD)
    block = evaluate_spend(w, ["m1", "m2"], adjust(STANDARD, {"sisters": BLOCK}))
    assert warn.verdict is Verdict.STRONG_WARNING
    assert block.verdict is Verdict.BLOCK
    assert rule in block.rules
    assert block.bits == pytest.approx(warn.bits)


def test_the_texts_say_what_to_do() -> None:
    w = scenario("E03")
    es = " ".join(evaluate_spend(w, ["m1", "m2"], STANDARD).explanations)
    assert "Remezclarlas por separado no lo arregla" in es
    en = " ".join(evaluate_spend(w, ["m1", "m2"], STANDARD, lang="en").explanations)
    assert "spend them in separate payments" in en
    w = scenario("E05")
    es = " ".join(evaluate_spend(w, ["m1", "m2"], STANDARD).explanations)
    assert "remezclar más no lo arregla. Gástalas en pagos distintos" in es


def test_the_advice_is_said_once_when_r4_and_r8_meet() -> None:
    w = scenario("E28")
    for lang, advice in (("es", "agos distintos"), ("en", "separate payments")):
        report = evaluate_spend(w, ["m1", "m2"], STANDARD, lang=lang)
        assert {"R4", "R8"} <= report.rules
        assert sum(advice in line for line in report.explanations) == 1


def test_the_profile_lines_show_it() -> None:
    assert "Hermanas de coinjoin (R4 y R8): bloqueo" in profile_lines(STRICT, "es")[1]
    assert (
        "Coinjoin sisters (R4 and R8): strong warning"
        in profile_lines(STANDARD, "en")[1]
    )
