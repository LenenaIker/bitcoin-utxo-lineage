"""Class suggestions."""

from __future__ import annotations

from thegreycow.core.model.domain import (
    Founder,
    FounderClass,
    Output,
    Tx,
    TxType,
    Wallet,
)
from thegreycow.core.privacy.suggest import PROVIDERS, providers_in, suggest


def deposit(tx_id: str, *founders: str | None) -> Tx:
    outputs = tuple(
        Output(f"{tx_id}:{i}", 100_000 + i, True, founder=f, vout=i)
        for i, f in enumerate(founders)
    )
    return Tx(tx_id, TxType.RECEIVE, (f"x{tx_id}:0",), outputs)


KRAKEN = Founder("KYC-1", FounderClass.KYC, "Kraken")


def wallet(*txs: Tx) -> Wallet:
    return Wallet(founders={KRAKEN.id: KRAKEN}, transactions=txs)


def test_h1_same_deposit_as_a_labelled_coin() -> None:
    w = wallet(deposit("d1", "KYC-1", None, None))
    found = suggest(w)
    assert set(found) == {"d1:1", "d1:2"}
    (sg,) = found["d1:1"]
    assert (sg.heuristic, sg.cls, sg.provider, sg.source) == (
        "H1",
        FounderClass.KYC,
        "Kraken",
        "d1:0",
    )
    assert sg.tag == "KYC:Kraken"
    assert sg.reason == (
        "d1:1 viene de la misma transacción que d1:0, que etiquetaste como KYC:Kraken."
    )


def test_h1_needs_a_labelled_sibling() -> None:
    w = wallet(deposit("d1", None, None), deposit("d2", "KYC-1"))
    assert suggest(w) == {}


def test_a_labelled_coin_gets_nothing() -> None:
    w = wallet(deposit("d1", "KYC-1"))
    assert suggest(w, {"d1:0": "Bisq", "d1": "Bisq"}) == {}


def test_h2_a_provider_in_the_label() -> None:
    w = wallet(deposit("d1", None))
    (sg,) = suggest(w, {"d1:0": "retirada de KRAKEN marzo"})["d1:0"]
    assert (sg.heuristic, sg.cls, sg.provider) == ("H2", FounderClass.KYC, "Kraken")
    assert sg.source == "retirada de KRAKEN marzo"
    assert "un exchange con KYC" in sg.reason


def test_h2_reads_the_transaction_label_too() -> None:
    w = wallet(deposit("d1", None, None))
    found = suggest(w, {"d1": "compra RoboSats"})
    assert [sg.tag for sg in found["d1:0"]] == ["P2P-trace:RoboSats"]
    assert [sg.tag for sg in found["d1:1"]] == ["P2P-trace:RoboSats"]
    assert "F2F-anon" in found["d1:0"][0].reason


def test_h2_ignores_case_and_accents_and_knows_other_spellings() -> None:
    assert providers_in("Retirada de BÍSQ") == ["Bisq"]
    assert providers_in("trato en hodl hodl") == ["HodlHodl"]
    assert providers_in("bit2me, sueldo") == ["Bit2Me"]


def test_h2_whole_words_only() -> None:
    assert providers_in("krakenite y peaches") == []
    assert providers_in("coinbase2") == []
    w = wallet(deposit("d1", None))
    assert suggest(w, {"d1:0": "peaches del mercado"}) == {}


def test_h2_two_providers_give_nothing() -> None:
    w = wallet(deposit("d1", None), deposit("d2", None))
    texts = {"d1:0": "Kraken o Bisq", "d2:0": "Bisq", "d2": "Kraken"}
    assert suggest(w, texts) == {}


def test_both_heuristics_on_one_coin() -> None:
    w = wallet(deposit("d1", "KYC-1", None))
    found = suggest(w, {"d1:1": "Bitstamp"})
    assert [(sg.heuristic, sg.tag) for sg in found["d1:1"]] == [
        ("H1", "KYC:Kraken"),
        ("H2", "KYC:Bitstamp"),
    ]


def test_only_own_deposit_outputs() -> None:
    payment = Tx(
        "p1",
        TxType.NORMAL,
        ("d1:0",),
        (Output("p1:0", 5, False, vout=0), Output("p1:1", 6, True, vout=1)),
    )
    foreign = Tx(
        "d2",
        TxType.RECEIVE,
        ("y:0",),
        (Output("d2:0", 7, False, vout=0),),
    )
    w = wallet(deposit("d1", "KYC-1"), payment, foreign)
    assert suggest(w, {"p1:1": "Kraken", "d2:0": "Kraken"}) == {}


def test_every_provider_is_found_by_its_name() -> None:
    for name in PROVIDERS:
        assert providers_in(f"de {name}.") == [name]


def test_h2_quotes_the_transaction_label_first() -> None:
    """Sparrow copies the tx label to the output with " (received)" after
    it: the reason quotes the user's own words."""
    w = wallet(deposit("d1", None))
    texts = {"d1": "retirada Kraken", "d1:0": "retirada Kraken (received)"}
    (sg,) = suggest(w, texts)["d1:0"]
    assert sg.source == "retirada Kraken"
