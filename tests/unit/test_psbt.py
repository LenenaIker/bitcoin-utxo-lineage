"""PSBT from in-memory BDK wallets fed with hand-made transactions.

The private descriptors exist only here, as the test signer: the app side
(``ChainSource``) gets the public ones.
"""

from __future__ import annotations

import os
import random
from dataclasses import replace

import bdkpython as bdk
import pytest

from thegreycow.core.select.fees import ScriptType, plan
from thegreycow.psbt import (
    SEQUENCE,
    PsbtError,
    anti_fee_sniping_locktime,
    build,
    verify,
)
from thegreycow.sync import ChainConfig, ChainSource

KIND = bdk.NetworkKind.TEST
NET = bdk.Network.REGTEST


def descriptor_pair(taproot: bool) -> tuple[str, bdk.Wallet]:
    """A public two-path descriptor of a fresh key, and its signing wallet.

    BDK does not parse private multipath descriptors with hardened steps, so
    the signer gets the receive and change descriptors separately.
    """
    secret = bdk.DescriptorSecretKey(KIND, bdk.Mnemonic(bdk.WordCount.WORDS12), None)
    make = bdk.Descriptor.new_bip86 if taproot else bdk.Descriptor.new_bip84
    receive = make(secret, bdk.KeychainKind.EXTERNAL, KIND)
    change = make(secret, bdk.KeychainKind.INTERNAL, KIND)
    public = str(receive).split("#")[0].replace("/0/*", "/<0;1>/*")
    signer = bdk.Wallet(receive, change, NET, bdk.Persister.new_in_memory())
    return public, signer


def raw_tx(outputs: list[tuple[bytes, int]]) -> bdk.Transaction:
    """A transaction from an unknown input paying ``(script, sats)`` outputs."""

    def varint(n: int) -> bytes:
        assert n < 0xFD
        return bytes([n])

    body = bytes.fromhex("02000000") + varint(1) + os.urandom(32)
    body += (0).to_bytes(4, "little") + varint(0) + bytes.fromhex("ffffffff")
    body += varint(len(outputs))
    for script, sats in outputs:
        body += sats.to_bytes(8, "little") + varint(len(script)) + script
    body += bytes(4)
    return bdk.Transaction(body)


def feed(wallets: list[bdk.Wallet], tx: bdk.Transaction) -> None:
    for w in wallets:
        w.apply_unconfirmed_txs([bdk.UnconfirmedTx(tx=tx, last_seen=1)])


@pytest.fixture
def setup() -> tuple[ChainSource, list[bdk.Wallet], list[str], str]:
    segwit, segwit_signer = descriptor_pair(taproot=False)
    taproot, taproot_signer = descriptor_pair(taproot=True)
    source = ChainSource(None, ChainConfig((segwit, taproot), "regtest", "tcp://x:1"))
    signers = [segwit_signer, taproot_signer]
    scripts = [
        w.reveal_next_address(bdk.KeychainKind.EXTERNAL).address.script_pubkey()
        for w in source.wallets
    ]
    for s in signers:
        s.reveal_next_address(bdk.KeychainKind.EXTERNAL)
    tx = raw_tx([(scripts[0].to_bytes(), 100_000), (scripts[1].to_bytes(), 250_000)])
    feed([*source.wallets, *signers], tx)
    txid = str(tx.compute_txid())
    _, payee = descriptor_pair(taproot=False)
    dest = str(payee.reveal_next_address(bdk.KeychainKind.EXTERNAL).address)
    return source, signers, [f"{txid}:0", f"{txid}:1"], dest


def test_psbt_spends_exactly_the_selection(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    source, signers, coins, dest = setup
    fees = plan(
        [100_000, 250_000],
        [ScriptType.P2WPKH, ScriptType.P2TR],
        200_000,
        feerate=3,
    )
    built = build(source, coins, dest, 200_000, fees)
    assert built.fee == fees.fee
    assert built.change == fees.change > 0
    psbt = built.psbt
    assert psbt.serialize()  # base64 for Sparrow

    for signer in signers:
        signer.sign(psbt)
    assert signers[0].finalize_psbt(psbt)
    final = psbt.extract_tx()
    assert len(final.input()) == 2
    assert str(final.compute_txid()) == built.txid


def test_no_change_when_the_plan_has_none(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    source, _, coins, dest = setup
    fees = plan([100_000], [ScriptType.P2WPKH], 99_500, feerate=1)
    assert not fees.has_change
    built = build(source, coins[:1], dest, 99_500, fees)
    assert built.change == 0
    assert built.fee == 500


def test_unknown_coin_or_bad_destination(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    source, _, coins, dest = setup
    fees = plan([100_000], [ScriptType.P2WPKH], 50_000, feerate=1)
    with pytest.raises(PsbtError, match="not an unspent coin"):
        build(source, ["00" * 32 + ":0"], dest, 50_000, fees)
    with pytest.raises(PsbtError, match="invalid destination"):
        build(source, coins[:1], "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq", 1, fees)


def test_verify_catches_a_different_plan(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    source, _, coins, dest = setup
    fees = plan([100_000], [ScriptType.P2WPKH], 50_000, feerate=1)
    built = build(source, coins[:1], dest, 50_000, fees)
    address = bdk.Address(dest, NET)
    with pytest.raises(PsbtError, match="spends"):
        verify(source, built.psbt, coins, address, 50_000, fees)
    with pytest.raises(PsbtError, match="amount"):
        verify(source, built.psbt, coins[:1], address, 50_001, fees)
    other = plan([100_000], [ScriptType.P2WPKH], 50_000, feerate=2)
    with pytest.raises(PsbtError, match="of change, not"):
        verify(source, built.psbt, coins[:1], address, 50_000, other)


def test_verify_catches_an_output_that_is_not_ours(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    """Read as if the change were the payment, the real payment is an output
    to someone else: verify refuses to hand it over as ours."""
    source, _, coins, _ = setup
    fees = plan([100_000], [ScriptType.P2WPKH], 50_000, feerate=1)
    built = build(source, coins[:1], setup[3], 50_000, fees)
    tx = built.psbt.extract_tx_unchecked_fee_rate()
    (change,) = [o for o in tx.output() if source.is_mine(o.script_pubkey)]
    as_payment = bdk.Address.from_script(change.script_pubkey, NET)
    with pytest.raises(PsbtError, match="not ours"):
        verify(source, built.psbt, coins[:1], as_payment, built.change, fees)


def test_verify_catches_a_different_fee(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    """Same change, one sat more of fee in the plan: only the fee differs."""
    source, _, coins, dest = setup
    fees = plan([100_000], [ScriptType.P2WPKH], 50_000, feerate=1)
    built = build(source, coins[:1], dest, 50_000, fees)
    address = bdk.Address(dest, NET)
    verify(source, built.psbt, coins[:1], address, 50_000, fees)
    more = replace(fees, fee=fees.fee + 1)
    with pytest.raises(PsbtError, match="sats of fee"):
        verify(source, built.psbt, coins[:1], address, 50_000, more)


def test_verify_catches_another_sequence(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An input whose nSequence is not the expected one is refused."""
    source, _, coins, dest = setup
    fees = plan([100_000], [ScriptType.P2WPKH], 50_000, feerate=1)
    built = build(source, coins[:1], dest, 50_000, fees)
    monkeypatch.setattr("thegreycow.psbt.SEQUENCE", 0xFFFFFFFF)
    with pytest.raises(PsbtError, match="nSequence"):
        verify(source, built.psbt, coins[:1], bdk.Address(dest, NET), 50_000, fees)


def test_change_goes_to_the_descriptor_of_the_payment_type(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    source, signers, coins, _ = setup
    _, payee = descriptor_pair(taproot=True)
    dest = str(payee.reveal_next_address(bdk.KeychainKind.EXTERNAL).address)
    # The SegWit coin pays a Taproot address: the change goes to the Taproot
    # account, and the SegWit coin enters as a foreign UTXO.
    fees = plan(
        [100_000],
        [ScriptType.P2WPKH],
        50_000,
        feerate=2,
        payment=ScriptType.P2TR,
        change=ScriptType.P2TR,
    )
    built = build(source, coins[:1], dest, 50_000, fees)
    assert built.change == fees.change > 0
    tx = built.psbt.extract_tx_unchecked_fee_rate()
    change = [o for o in tx.output() if o.value.to_sat() == fees.change]
    assert len(change) == 1
    assert change[0].script_pubkey.to_bytes()[:2] == b"\x51\x20"  # P2TR
    assert source.wallets[1].is_mine(change[0].script_pubkey)
    signers[0].sign(built.psbt)
    assert signers[0].finalize_psbt(built.psbt)
    assert str(built.psbt.extract_tx().compute_txid()) == built.txid


def test_verify_catches_a_change_of_another_type(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    source, _, coins, dest = setup
    fees = plan([100_000], [ScriptType.P2WPKH], 50_000, feerate=1)
    built = build(source, coins[:1], dest, 50_000, fees)
    wrong = replace(fees, change_type=ScriptType.P2TR)
    with pytest.raises(PsbtError, match="type"):
        verify(source, built.psbt, coins[:1], bdk.Address(dest, NET), 50_000, wrong)


def test_no_descriptor_for_the_change_type(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    source, _, coins, dest = setup
    fees = plan(
        [100_000], [ScriptType.P2WPKH], 50_000, feerate=1, change=ScriptType.P2PKH
    )
    with pytest.raises(PsbtError, match="no descriptor"):
        build(source, coins[:1], dest, 50_000, fees)


def test_every_input_enables_the_lock_time(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    """A SegWit coin (local) and a Taproot one (foreign UTXO) both get
    0xfffffffd: with 0xffffffff on every input the lock time does nothing."""
    source, _, coins, dest = setup
    fees = plan(
        [100_000, 250_000],
        [ScriptType.P2WPKH, ScriptType.P2TR],
        200_000,
        feerate=3,
    )
    tx = build(source, coins, dest, 200_000, fees).psbt.extract_tx_unchecked_fee_rate()
    assert [i.sequence for i in tx.input()] == [SEQUENCE, SEQUENCE]
    assert tx.is_explicitly_rbf()
    assert tx.lock_time() == 0  # the in-memory wallets know no tip


def test_lock_time_follows_bitcoin_core() -> None:
    """Core 29: the tip, one time in ten up to 99 blocks back; 0 without a
    known tip."""
    rng = random.Random(7)
    draws = [anti_fee_sniping_locktime(900_000, rng) for _ in range(5_000)]
    assert all(900_000 - 100 < d <= 900_000 for d in draws)
    back = sum(1 for d in draws if d != 900_000) / len(draws)
    assert 0.07 < back < 0.12  # 10 % minus the draws of 0 blocks back
    assert anti_fee_sniping_locktime(None, rng) == 0
    assert anti_fee_sniping_locktime(0, rng) == 0


def test_verify_catches_a_far_lock_time(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    source, _, coins, dest = setup
    fees = plan([100_000], [ScriptType.P2WPKH], 50_000, feerate=1)
    built = build(source, coins[:1], dest, 50_000, fees)
    address = bdk.Address(dest, NET)
    verify(source, built.psbt, coins[:1], address, 50_000, fees, height=0)
    with pytest.raises(PsbtError, match="locks to height 0"):
        verify(source, built.psbt, coins[:1], address, 50_000, fees, height=900_000)


def test_verify_catches_change_to_a_receive_address(
    setup: tuple[ChainSource, list[bdk.Wallet], list[str], str],
) -> None:
    """The change must go to the change branch."""
    source, _, coins, dest = setup
    fees = plan([100_000], [ScriptType.P2WPKH], 50_000, feerate=1)
    wallet = source.wallets[0]
    receive = wallet.reveal_next_address(bdk.KeychainKind.EXTERNAL).address
    address = bdk.Address(dest, NET)
    outpoint = coins[0].split(":")
    psbt = (
        bdk.TxBuilder()  # type: ignore[no-untyped-call]
        .add_utxo(
            bdk.OutPoint(txid=bdk.Txid.from_string(outpoint[0]), vout=int(outpoint[1]))
        )
        .manually_selected_only()
        .add_recipient(address.script_pubkey(), bdk.Amount.from_sat(50_000))
        .drain_to(receive.script_pubkey())
        .fee_absolute(bdk.Amount.from_sat(fees.fee))
        .set_exact_sequence(SEQUENCE)
        .finish(wallet)
    )
    with pytest.raises(PsbtError, match="change branch"):
        verify(source, psbt, coins[:1], address, 50_000, fees)
