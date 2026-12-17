"""Trail cuts in the model."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from thegreycow.bip329 import WarningKind, apply_labels, parse_jsonl
from thegreycow.core.cuts.cuts import (
    CutQuality,
    CutState,
    WeakReason,
    problems,
    service_fee,
    status,
)
from thegreycow.core.model.domain import Cut, CutFee, CutKind, Settings, Wallet
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.anonset import AnonsetEngine, Observer
from thegreycow.core.privacy.evaluate import evaluate_spend
from thegreycow.core.privacy.params import STANDARD
from thegreycow.store import Store
from thegreycow.wallet_file import WalletFileError, dump_data, parse

BASE: dict[str, Any] = {
    "founders": [
        {"id": "K1", "class": "KYC", "provider": "Kraken"},
        {"id": "K2", "class": "KYC", "provider": "Bitstamp"},
    ],
    "transactions": [
        {
            "id": "d1",
            "type": "receive",
            "height": 100,
            "outputs": [{"id": "u1", "amount": 200500, "founder": "K1"}],
        },
        {
            "id": "cj1",
            "type": "coinjoin",
            "height": 110,
            "k": {100000: 100},
            "k_pair": {100000: 10},
            "foreign_inputs": 95,
            "inputs": ["u1"],
            "outputs": [
                {"id": "m1", "amount": 100000},
                {"id": "m2", "amount": 100000},
            ],
        },
        {
            "id": "o1",
            "type": "normal",
            "height": 200,
            "inputs": ["m1"],
            "outputs": [{"id": "svc1", "amount": 99800, "own": False}],
        },
    ],
}


def wallet(
    *,
    back_height: int | None = 3000,
    back_amount: int = 60000,
    sent: tuple[str, ...] = ("m1",),
    extra: list[dict[str, Any]] | None = None,
    settings: dict[str, Any] | None = None,
) -> Wallet:
    data = copy.deepcopy(BASE)
    data["transactions"] += extra or []
    back: dict[str, Any] = {
        "id": "b1",
        "type": "receive",
        "outputs": [{"id": "r1", "amount": back_amount, "address": "bc1qback"}],
    }
    if back_height is not None:
        back["height"] = back_height
    data["transactions"].append(back)
    data["cuts"] = [
        {"id": "c1", "kind": "fedimint", "sent": list(sent), "returns": ["r1"]}
    ]
    if settings:
        data["settings"] = settings
    return parse(data).wallet


def test_a_strong_cut_breaks_the_ancestry_and_keeps_the_founders() -> None:
    w = wallet()
    st = status(w, w.cuts[0])
    assert st.state is CutState.RETURNED
    assert st.quality is CutQuality.STRONG
    assert st.wait == 2800
    g = AncestryGraph(w)
    assert g.ancestors("r1") == frozenset()
    assert g.founders("r1") == {"K1"}
    assert g.unlabelled_roots("r1") == frozenset()
    assert g.inherited_from("r1") == ("m1",)
    assert AnonsetEngine(g, STANDARD).anonset("r1") == 1.0
    report = evaluate_spend(w, ["r1", "m2"], STANDARD)
    assert not report.rules & {"R0", "R4", "R8"}


def test_a_cut_that_comes_back_soon_is_weak_and_keeps_the_ancestry() -> None:
    w = wallet(back_height=210)
    st = status(w, w.cuts[0])
    assert st.quality is CutQuality.WEAK
    assert st.reasons == (WeakReason.SOON,)
    g = AncestryGraph(w)
    assert g.ancestors("r1") == {"m1", "u1"}
    assert g.cut_parents("r1") == ("m1",)
    assert g.same_cluster("r1", "m1")
    engine = AnonsetEngine(g, STANDARD)
    assert engine.anonset("r1") == pytest.approx(engine.anonset("m1"))
    assert g.blind_hops("r1") == 1
    assert evaluate_spend(w, ["r1", "m2"], STANDARD).rules & {"R4", "R8"}


def test_a_matching_amount_makes_it_weak() -> None:
    w = wallet(back_amount=99000)
    st = status(w, w.cuts[0])
    assert st.quality is CutQuality.WEAK
    assert st.reasons == (WeakReason.AMOUNT,)
    assert st.matches == (("b1", "m1"),)


def test_the_thresholds_are_settings() -> None:
    w = wallet(
        back_height=400,
        back_amount=99000,
        settings={"cut_min_wait_blocks": 144, "cut_amount_tolerance": 0.001},
    )
    assert status(w, w.cuts[0]).quality is CutQuality.STRONG


def test_an_unconfirmed_return_is_pending_and_keeps_the_ancestry() -> None:
    w = wallet(back_height=None)
    st = status(w, w.cuts[0])
    assert st.quality is CutQuality.PENDING
    assert AncestryGraph(w).ancestors("r1") == {"m1", "u1"}


def test_a_return_without_anything_sent_is_an_unlabelled_deposit() -> None:
    data = copy.deepcopy(BASE)
    data["transactions"] = data["transactions"][:2]
    data["transactions"].append(
        {"id": "b1", "type": "receive", "outputs": [{"id": "r1", "amount": 60000}]}
    )
    data["cuts"] = [{"id": "c1", "sent": ["m1"], "returns": ["r1"]}]
    w = parse(data).wallet
    st = status(w, w.cuts[0])
    assert st.quality is CutQuality.ORPHAN
    assert "R0" in evaluate_spend(w, ["r1"], STANDARD).rules


def test_states_before_coming_back() -> None:
    data = copy.deepcopy(BASE)
    data["cuts"] = [{"id": "c1", "sent": ["m1", "m2"]}]
    w = parse(data).wallet
    st = status(w, w.cuts[0])
    assert st.state is CutState.OPEN
    assert st.quality is CutQuality.NONE
    assert st.unspent_sent == ("m2",)
    data["transactions"] = data["transactions"][:2]
    w = parse(data).wallet
    assert status(w, w.cuts[0]).state is CutState.PLANNED


def test_an_unlabelled_root_of_what_was_sent_passes_on() -> None:
    data = copy.deepcopy(BASE)
    del data["transactions"][0]["outputs"][0]["founder"]
    data["transactions"].append(
        {
            "id": "b1",
            "type": "receive",
            "height": 3000,
            "outputs": [{"id": "r1", "amount": 60000}],
        }
    )
    data["cuts"] = [{"id": "c1", "sent": ["m1"], "returns": ["r1"]}]
    w = parse(data).wallet
    assert AncestryGraph(w).unlabelled_roots("r1") == {"u1"}


def test_founders_that_meet_only_in_a_cut_are_not_linked_for_the_chain() -> None:
    extra = [
        {
            "id": "d2",
            "type": "receive",
            "height": 120,
            "outputs": [{"id": "u2", "amount": 150000, "founder": "K2"}],
        },
        {
            "id": "o2",
            "type": "normal",
            "height": 210,
            "inputs": ["u2"],
            "outputs": [{"id": "svc2", "amount": 149800, "own": False}],
        },
    ]
    w = wallet(sent=("m1", "u2"), extra=extra, back_amount=200000)
    g = AncestryGraph(w)
    assert g.founders("r1") == {"K1", "K2"}
    assert g.linked_founders("r1") == frozenset()
    engine = AnonsetEngine(g, STANDARD)
    assert engine.already_linked("K1", "K2", Observer.CHAIN) == 0.0


def test_problems_are_reported() -> None:
    w = wallet()
    assert problems(w) == []
    bad = Wallet(
        founders=w.founders,
        transactions=w.transactions,
        cuts=(Cut("c1", sent=("m1",)), Cut("c2", sent=("m1",), returns=("m2",))),
    )
    errors = problems(bad)
    assert any("already in cut c1" in e for e in errors)
    assert any("not a deposit" in e for e in errors)
    data = copy.deepcopy(BASE)
    data["cuts"] = [{"id": "Bad Id"}]
    with pytest.raises(WalletFileError, match="id must be"):
        parse(data)


def test_the_wallet_file_round_trips() -> None:
    w = wallet(settings={"cut_fees": {"monero": {"rate": 0.02, "fixed": 1000}}})
    data = dump_data_of(w)
    assert data["cuts"] == [
        {"id": "c1", "kind": "fedimint", "sent": ["m1"], "returns": ["r1"]}
    ]
    assert parse(data).wallet == w
    assert w.settings.cut_fees[CutKind.MONERO] == CutFee(0.02, 1000)


def dump_data_of(w: Wallet) -> dict[str, Any]:
    from thegreycow.core.privacy.params import BUILTIN_PROFILES
    from thegreycow.wallet_file import WalletFile

    return dump_data(WalletFile(wallet=w, profiles=dict(BUILTIN_PROFILES)))


def test_the_store_keeps_the_cut_settings() -> None:
    settings = Settings(
        cut_min_wait_blocks=500,
        cut_amount_tolerance=0.1,
        cut_min_amount=20000,
        cut_fees={CutKind.ZCASH: CutFee(0.01, 50)},
        planned_payment=1_000_000,
    )
    with Store(":memory:") as store:
        store.save_settings(settings)
        assert store.load_wallet().settings == settings


def test_service_fee() -> None:
    s = Settings()
    assert service_fee(s, CutKind.FEDIMINT, 100_000) == 500
    assert service_fee(s, CutKind.MONERO, 1001) == 31
    s = Settings(cut_fees={CutKind.OTHER: CutFee(0.0, 700)})
    assert service_fee(s, CutKind.OTHER, 100_000) == 700


def labelled(records: list[str]) -> Any:
    data = copy.deepcopy(BASE)
    data["transactions"].append(
        {
            "id": "b1",
            "type": "receive",
            "height": 3000,
            "outputs": [
                {"id": "r1", "amount": 60000, "address": "bc1qback"},
                {"id": "r2", "amount": 30000, "address": "bc1qother"},
            ],
        }
    )
    return apply_labels(parse(data).wallet, parse_jsonl("\n".join(records)))


def test_labels_declare_a_cut() -> None:
    applied = labelled(
        [
            '{"type": "output", "ref": "cj1:0", "label": "tgc:cut:c1:fedimint"}',
            '{"type": "output", "ref": "b1:0", "label": "came back tgc:return:c1"}',
        ]
    )
    assert applied.wallet.cuts == (
        Cut("c1", CutKind.FEDIMINT, sent=("m1",), returns=("r1",)),
    )
    assert not applied.warnings
    assert AncestryGraph(applied.wallet).founders("r1") == {"K1"}


def test_a_labelled_address_makes_a_return() -> None:
    applied = labelled(
        [
            '{"type": "output", "ref": "cj1:0", "label": "tgc:cut:c1"}',
            '{"type": "addr", "ref": "bc1qback", "label": "tgc:return:c1"}',
        ]
    )
    (cut,) = applied.wallet.cuts
    assert cut.returns == ("r1",)
    assert cut.addresses == ("bc1qback",)
    assert cut.kind is CutKind.OTHER


def test_bad_cut_tags_warn() -> None:
    applied = labelled(
        [
            '{"type": "output", "ref": "cj1:0", "label": "tgc:cut:c1:paypal"}',
            '{"type": "output", "ref": "cj1:1", "label": "tgc:cut:c1 tgc:cut:c2"}',
            '{"type": "output", "ref": "b1:0", "label": "tgc:return:c1 tgc:KYC"}',
        ]
    )
    kinds = [w.kind for w in applied.warnings]
    assert kinds.count(WarningKind.BAD_CUT) == 3
    assert WarningKind.UNKNOWN_CLASS not in kinds
    (cut,) = applied.wallet.cuts
    assert cut.returns == ("r1",)
    assert applied.wallet.tx("b1").outputs[0].founder is None


RECUT: list[dict[str, Any]] = [
    {
        "id": "o2",
        "type": "normal",
        "height": 3100,
        "inputs": ["r1"],
        "outputs": [{"id": "svc2", "amount": 59800, "own": False}],
    },
    {
        "id": "b2",
        "type": "receive",
        "height": 6000,
        "outputs": [{"id": "r9", "amount": 20000, "address": "bc1qagain"}],
    },
]


def recut(back_height: int) -> Wallet:
    """r1, the return of c1, is sent again to c2 and comes back as r9."""
    data = copy.deepcopy(BASE)
    data["transactions"].append(
        {
            "id": "b1",
            "type": "receive",
            "height": back_height,
            "outputs": [{"id": "r1", "amount": 60000, "address": "bc1qback"}],
        }
    )
    data["transactions"] += copy.deepcopy(RECUT)
    data["cuts"] = [
        {"id": "c1", "sent": ["m1"], "returns": ["r1"]},
        {"id": "c2", "sent": ["r1"], "returns": ["r9"]},
    ]
    return parse(data).wallet


def test_a_return_can_be_cut_again() -> None:
    """A coin is sent to one cut and comes back from one cut at most, and the
    two may differ."""
    w = recut(back_height=210)  # c1 weak: r1 keeps the ancestry of m1
    assert problems(w) == []
    assert status(w, w.cuts[0]).quality is CutQuality.WEAK
    assert status(w, w.cuts[1]).quality is CutQuality.STRONG
    g = AncestryGraph(w)
    assert g.founders("r9") == {"K1"}
    assert g.ancestors("r9") == frozenset()
    assert g.inherited_from("r9") == ("r1",)
    assert evaluate_spend(w, ["r9", "m2"], STANDARD).rules.isdisjoint({"R4", "R8"})


def test_a_coin_is_still_sent_to_one_cut_only() -> None:
    w = recut(back_height=3000)
    twice = Wallet(
        founders=w.founders,
        transactions=w.transactions,
        cuts=(*w.cuts, Cut("c3", sent=("r1",))),
    )
    assert any("r1 is already in cut c2" in e for e in problems(twice))
    back_twice = Wallet(
        founders=w.founders,
        transactions=w.transactions,
        cuts=(*w.cuts, Cut("c3", returns=("r9",))),
    )
    assert any("r9 is already in cut c2" in e for e in problems(back_twice))


def test_labels_cut_a_return_again() -> None:
    applied = labelled(
        [
            '{"type": "output", "ref": "cj1:0", "label": "tgc:cut:c1"}',
            '{"type": "output", "ref": "b1:0", "label": "tgc:return:c1 tgc:cut:c2"}',
        ]
    )
    assert not applied.warnings
    assert applied.wallet.cuts == (
        Cut("c1", sent=("m1",), returns=("r1",)),
        Cut("c2", sent=("r1",)),
    )
