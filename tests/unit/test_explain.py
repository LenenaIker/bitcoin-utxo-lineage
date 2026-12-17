from __future__ import annotations

import pytest
from scenario_loader import load_all

from thegreycow.core.model.domain import Founder, FounderClass, Wallet
from thegreycow.core.presentation.explain import (
    LANGS,
    describe,
    fmt_anonset,
    join,
    rounds_text,
)
from thegreycow.core.presentation.explain_messages import MESSAGES
from thegreycow.core.privacy.evaluate import evaluate_coinjoin, evaluate_spend
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.rules.findings import Finding, FirstLink


def test_a_repeated_message_key_fails() -> None:
    from thegreycow.core.presentation import explain_messages

    with pytest.raises(RuntimeError, match="repeated message keys: R0"):
        explain_messages._merged(MESSAGES, {"R0": {"es": "x", "en": "x"}})
    assert MESSAGES["R0"]["es"] != "x"


def test_every_message_has_every_language() -> None:
    for key, texts in MESSAGES.items():
        assert set(texts) == set(LANGS), key


@pytest.mark.parametrize(
    ("value", "text"),
    [(35.3, "35"), (7.3, "7"), (139.6, "140"), (50.5, "51"), (0.6, "1")],
)
def test_anonsets_round_half_up(value: float, text: str) -> None:
    assert fmt_anonset(value) == text


def test_join_and_plurals() -> None:
    assert join(["a"]) == "a"
    assert join(["a", "b"]) == "a y b"
    assert join(["a", "b", "c"], "en") == "a, b and c"
    assert rounds_text(1) == "1 ronda"
    assert rounds_text(3, "en") == "3 rounds"


@pytest.mark.parametrize("lang", LANGS)
def test_every_finding_of_the_scenarios_is_explained(lang: str) -> None:
    """Each finding above PERMIT gets exactly one sentence, in both languages."""
    rules_seen: set[str] = set()
    for sc in load_all():
        w = sc.wallet_file
        for case in sc.cases:
            for profile in case.expected:
                p = w.profiles[profile]
                if case.kind.value == "spend":
                    r = evaluate_spend(
                        w.wallet,
                        case.coins,
                        p,
                        height=case.height,
                        destination=case.destination,
                        lang=lang,
                    )
                    shown = [f for f in r.findings if f.verdict > Verdict.PERMIT]
                    # The cost line, and the leak's when it is the worst.
                    assert r.cost is not None
                    leak = str(r.cost.worst.observer) == "leak" and r.bits > 0
                    extra = len(r.explanations) - len(shown)
                    assert extra in ((1, 2) if leak else (0, 1)), r.explanations
                elif case.kind.value == "coinjoin":
                    r = evaluate_coinjoin(w.wallet, case.coins, p, lang=lang)
                    assert len(r.explanations) == len(r.findings)
                else:
                    continue
                assert all(t and "{" not in t for t in r.explanations)
                rules_seen |= r.rules
    assert rules_seen == {f"R{i}" for i in range(10)}


def test_r5_names_a_repeated_provider_once() -> None:
    founders = {
        "a": Founder("a", FounderClass.KYC, provider="Kraken"),
        "b": Founder("b", FounderClass.KYC, provider="Kraken"),
        "c": Founder("c", FounderClass.KYC, provider="Kraken"),
        "d": Founder("d", FounderClass.P2P_TRACE, provider="Bisq"),
    }
    wallet = Wallet(founders=founders, transactions=())
    same = Finding(Verdict.WARNING, FirstLink((("a", "b"), ("a", "c"), ("b", "c"))))
    assert describe(same, wallet) == (
        "Une por primera vez tus monedas de 3 orígenes: Kraken (3 depósitos distintos)."
    )
    mixed = Finding(Verdict.WARNING, FirstLink((("a", "b"), ("a", "d"))))
    assert describe(mixed, wallet, "en") == (
        "It links your coins from 3 origins: Kraken (two separate deposits)"
        " and Bisq for the first time."
    )


def test_an_origin_without_a_name_is_shown_short() -> None:
    from thegreycow.core.model.domain import Founder, FounderClass
    from thegreycow.core.presentation.explain import founder_name

    txid = "6e7084642b1647c3db657a472cf7fa2cb213f28f1675a1f7a5a3d76a7e2c6b9b"
    unnamed = Founder(txid, FounderClass.P2P_TRACE)
    assert founder_name(unnamed) == "6e708464…"
    assert founder_name(unnamed, "es") == "un depósito sin nombre (6e708464…)"
    assert founder_name(unnamed, "en") == "an unnamed deposit (6e708464…)"
    assert founder_name(Founder("f1", FounderClass.KYC), "es") == "f1"
    named = Founder(txid, FounderClass.KYC, provider="Kraken")
    assert founder_name(named, "es") == "Kraken"
