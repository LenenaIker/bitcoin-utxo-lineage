"""Sync without a network: descriptors, BDK wallets on disk, store updates."""

from __future__ import annotations

from pathlib import Path

import bdkpython as bdk
import pytest

from thegreycow.core.model.detect import ChainInput, ChainOutput, ChainTx
from thegreycow.core.model.domain import TxType
from thegreycow.store import CoinjoinStatus, Store
from thegreycow.sync import (
    ChainConfig,
    ChainSource,
    DescriptorError,
    apply_chain,
    load_config,
    parse_descriptor,
    pick_descriptors,
    save_config,
)


def keys() -> tuple[str, str]:
    """A public and a private two-path descriptor of a random test key."""
    mnemonic = bdk.Mnemonic(bdk.WordCount.WORDS12)
    secret = bdk.DescriptorSecretKey(bdk.NetworkKind.TEST, mnemonic, None)
    desc = bdk.Descriptor.new_bip84(
        secret, bdk.KeychainKind.EXTERNAL, bdk.NetworkKind.TEST
    )
    public = str(desc).split("#")[0].replace("/0/*", "/<0;1>/*")
    private = desc.to_string_with_secret().split("#")[0].replace("/0/*", "/<0;1>/*")
    return public, private


def test_public_two_path_descriptor_is_accepted() -> None:
    public, _ = keys()
    assert parse_descriptor(public, "regtest").is_multipath()


def test_prv_inside_a_public_key_is_not_a_private_key() -> None:
    """Four letters like "tprv" can turn up inside a tpub; only a key that
    starts with them is private. This one is not even valid."""
    public, _ = keys()
    key = public.split("]")[1].split("/")[0]
    forged = public.replace(key, key[:20] + "tprv" + key[24:])
    with pytest.raises(DescriptorError) as info:
        parse_descriptor(forged, "regtest")
    assert info.value.key == "desc_invalid"


def test_private_descriptor_is_refused() -> None:
    _, private = keys()
    with pytest.raises(DescriptorError, match="private key"):
        parse_descriptor(private, "regtest")


def test_mainnet_keys_on_a_test_network() -> None:
    xpub = (
        "wpkh([73c5da0a/84h/0h/0h]xpub6CatWdiZiodmUeTDp8LT5or8nmbKNcuyvz7WyksVFkKB4"
        "RHwCD3XyuvPEbvqAQY3rAPshWcMLoP2fMFMKHPJ4ZeZXYVUhLv1VMrjPC7PW6V/<0;1>/*)"
    )
    assert parse_descriptor(xpub, "bitcoin").is_multipath()
    with pytest.raises(DescriptorError, match="mainnet keys"):
        parse_descriptor(xpub, "regtest")


@pytest.mark.parametrize(
    ("change", "network", "error"),
    [
        (lambda d: d.replace("/<0;1>/*", "/0/*"), "regtest", "two-path"),
        (lambda d: d, "mars", "unknown network"),
        (lambda d: d[:-5], "regtest", "invalid"),
        (lambda d: d, "bitcoin", r"test network \(tpub\): choose testnet"),
    ],
)
def test_bad_descriptors(change: object, network: str, error: str) -> None:
    public, _ = keys()
    with pytest.raises(DescriptorError, match=error):
        parse_descriptor(change(public), network)  # type: ignore[operator]


def test_chain_source_keeps_bdk_state_in_the_encrypted_store(tmp_path: Path) -> None:
    public, _ = keys()
    config = ChainConfig((public,), "regtest", "tcp://127.0.0.1:1")
    with Store.open_dir(tmp_path, "pw") as store:
        source = ChainSource(store, config)
        assert source.chain_txs() == []
        assert source.tip_height() == 0
        address = source.wallets[0].reveal_next_address(bdk.KeychainKind.EXTERNAL)
        source.persist()
        assert source.is_mine(address.address.script_pubkey())
    with Store.open_dir(tmp_path, "pw") as store:
        again = ChainSource(store, config)
        assert again.wallets[0].derivation_index(bdk.KeychainKind.EXTERNAL) == 0
        assert len(store.bdk_changesets(public)) == 1  # merged on opening
    assert [p.name for p in tmp_path.iterdir()] == ["tgc.sqlite"]


def test_chain_source_of_a_plain_store_keeps_bdk_files(tmp_path: Path) -> None:
    """Data directories of v0.2 to v0.6, until tgc encrypt."""
    import sqlite3

    sqlite3.connect(tmp_path / "tgc.sqlite").execute("CREATE TABLE x (y)").close()
    public, _ = keys()
    config = ChainConfig((public,), "regtest", "tcp://127.0.0.1:1")
    with Store.open_dir(tmp_path) as store:
        assert not store.encrypted
        source = ChainSource(store, config)
        address = source.wallets[0].reveal_next_address(bdk.KeychainKind.EXTERNAL)
        source.persist()
    assert (tmp_path / "bdk-0.sqlite").exists()
    with Store.open_dir(tmp_path) as store:
        assert ChainSource(store, config).is_mine(address.address.script_pubkey())


def test_config_round_trip(tmp_path: Path) -> None:
    public, _ = keys()
    with Store.open_dir(tmp_path) as store:
        assert load_config(store) is None
        config = ChainConfig((public,), "regtest", "tcp://127.0.0.1:50001", 80)
        save_config(store, config)
        assert load_config(store) == config


def _round(txid: str, own_txid: str) -> ChainTx:
    inputs = (ChainInput(own_txid, 0), ChainInput("f1", 0), ChainInput("f2", 0))
    outputs = (
        ChainOutput(0, 1000, True),
        ChainOutput(1, 1000, False),
        ChainOutput(2, 1000, False),
    )
    return ChainTx(txid, inputs, outputs, 11)


def test_apply_chain_keeps_labels_and_user_verdicts(tmp_path: Path) -> None:
    deposit = ChainTx("d1", (ChainInput("x", 0),), (ChainOutput(0, 5000, True),), 10)
    chain = [deposit, _round("cj1", "d1")]
    with Store.open_dir(tmp_path) as store:
        report = apply_chain(store, chain, 12)
        assert report.new_candidates == ("cj1",)
        assert store.load_wallet().transactions[1].type is TxType.NORMAL
        store.upsert_label({"type": "output", "ref": "d1:0", "label": "tgc:KYC"})
        store.set_candidate("cj1", CoinjoinStatus.CONFIRMED, "kruw")
        report = apply_chain(store, chain, 13)
        assert report.new_candidates == ()
        wf = store.load()
        cj = wf.wallet.transactions[1]
        assert cj.type is TxType.COINJOIN
        assert cj.round is not None and cj.round.coordinator == "kruw"
        assert wf.wallet.tip_height == 13
        assert wf.wallet.transactions[0].outputs[0].founder == "d1"


def test_pick_descriptors_keeps_the_two_path_one_of_sparrow() -> None:
    """Sparrow's Output Descriptor export, pasted whole: the
    comments go, and the single-path halves are left out."""
    public, _ = keys()
    receive = public.replace("/<0;1>/*", "/0/*")
    change = public.replace("/<0;1>/*", "/1/*")
    text = (
        f"# Receive and change descriptor:\n{public}\n\n\n"
        f"# Receive descriptor:\n{receive}\n\n# Change descriptor:\n{change}\n"
    )
    assert pick_descriptors(text) == ((public,), 2)
    assert pick_descriptors(f" {receive} \n") == ((receive,), 0)
    assert pick_descriptors("# nothing\n\n") == ((), 0)


def test_descriptor_errors_speak_the_language_asked() -> None:
    public, _ = keys()
    with pytest.raises(DescriptorError) as info:
        parse_descriptor(public, "bitcoin")
    assert "test network (tpub)" in str(info.value)
    assert info.value.text("es").startswith(
        "El descriptor tiene claves de una red de prueba (tpub)"
    )
