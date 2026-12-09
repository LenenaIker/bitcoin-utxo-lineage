"""Descriptors composed from a fingerprint and account xpubs (accounts.py)."""

from __future__ import annotations

import bdkpython as bdk
import pytest

from thegreycow.accounts import (
    Account,
    _b58check_decode,
    _b58check_encode,
    account_path,
    compose,
)
from thegreycow.sync import DescriptorError

MNEMONIC = bdk.Mnemonic.from_string("abandon " * 11 + "about")
FINGERPRINT = "73c5da0a"
# BIP84 test vector of the "abandon ... about" seed, account 0 on mainnet.
XPUB_84 = (
    "xpub6CatWdiZiodmUeTDp8LT5or8nmbKNcuyvz7WyksVFkKB4RHwCD3XyuvPEbvqAQY3rAPshWc"
    "MLoP2fMFMKHPJ4ZeZXYVUhLv1VMrjPC7PW6V"
)


def root(network: str) -> bdk.DescriptorSecretKey:
    kind = bdk.NetworkKind.MAIN if network == "bitcoin" else bdk.NetworkKind.TEST
    return bdk.DescriptorSecretKey(kind, MNEMONIC, None)


def account_xpub(network: str, path: str) -> str:
    """The account xpub as a wallet shows it, without origin or children."""
    public = str(root(network).derive(bdk.DerivationPath(f"m/{path}")).as_public())
    return public.split("]")[1].split("/")[0]


def with_version(xpub: str, version: str) -> str:
    raw = _b58check_decode(xpub)
    assert raw is not None
    return _b58check_encode(bytes.fromhex(version) + raw[4:])


def test_the_bip84_vector() -> None:
    assert account_xpub("bitcoin", "84h/0h/0h") == XPUB_84
    (desc,) = compose(
        FINGERPRINT, (Account("segwit", XPUB_84, "84h/0h/0h"),), "bitcoin"
    )
    assert desc.startswith(f"wpkh([{FINGERPRINT}/84'/0'/0']{XPUB_84}/<0;1>/*)#")


@pytest.mark.parametrize(
    ("wallet", "network", "segwit", "taproot"),
    [
        ("wasabi", "bitcoin", "84h/0h/0h", "86h/0h/0h"),
        ("wasabi", "regtest", "84h/0h/0h", "86h/0h/0h"),
        ("wasabi", "testnet4", "84h/1h/0h", "86h/1h/0h"),
        ("wasabi", "signet", "84h/1h/0h", "86h/1h/0h"),
        ("standard", "bitcoin", "84h/0h/0h", "86h/0h/0h"),
        ("standard", "regtest", "84h/1h/0h", "86h/1h/0h"),
        ("standard", "testnet", "84h/1h/0h", "86h/1h/0h"),
    ],
)
def test_preset_paths(wallet: str, network: str, segwit: str, taproot: str) -> None:
    assert account_path(wallet, "segwit", network) == segwit
    assert account_path(wallet, "taproot", network) == taproot


def test_wasabi_has_no_testnet3_account() -> None:
    with pytest.raises(DescriptorError, match="Wasabi has no accounts on testnet"):
        account_path("wasabi", "segwit", "testnet")


def test_the_composed_wallet_gives_the_addresses_of_the_seed() -> None:
    """Wasabi on regtest: coin type 0, tpub keys, a SegWit and a Taproot
    account. The composed descriptors give the addresses of the seed."""
    accounts = tuple(
        Account(kind, account_xpub("regtest", path), path)
        for kind, path in (("segwit", "84h/0h/0h"), ("taproot", "86h/0h/0h"))
    )
    composed = compose(FINGERPRINT.upper(), accounts, "regtest")
    assert composed[0].startswith("wpkh(") and composed[1].startswith("tr(")
    for desc, path, function in zip(
        composed, ("84h/0h/0h", "86h/0h/0h"), ("wpkh", "tr"), strict=True
    ):
        secret = root("regtest").derive(bdk.DerivationPath(f"m/{path}"))
        mine = bdk.Descriptor(f"{function}({secret}/0/*)", bdk.NetworkKind.TEST)
        ours = bdk.Descriptor(desc, bdk.NetworkKind.TEST).to_single_descriptors()[0]
        assert mine.derive_address(0, bdk.Network.REGTEST) == ours.derive_address(
            0, bdk.Network.REGTEST
        )


def test_zpub_and_vpub_become_xpub_and_tpub() -> None:
    zpub = with_version(XPUB_84, "04b24746")
    (desc,) = compose(FINGERPRINT, (Account("segwit", zpub, "84h/0h/0h"),), "bitcoin")
    assert XPUB_84 in desc
    tpub = account_xpub("regtest", "84h/1h/0h")
    vpub = with_version(tpub, "045f1cf6")
    (desc,) = compose(FINGERPRINT, (Account("segwit", vpub, "m/84'/1'/0'"),), "regtest")
    assert tpub in desc


@pytest.mark.parametrize(
    ("account", "network", "error"),
    [
        (
            Account("segwit", XPUB_84, "84h/0h/0h"),
            "regtest",
            "of mainnet .*choose bitcoin",
        ),
        (Account("segwit", XPUB_84, "84h/0h/1h"), "bitcoin", "child 0h, but the path"),
        (Account("segwit", XPUB_84, "84h/0h"), "bitcoin", "depth 3, but the path"),
        (Account("segwit", XPUB_84, "84x/0h/0h"), "bitcoin", "invalid derivation path"),
        (Account("taproot", XPUB_84[:-1] + "W", "86h/0h/0h"), "bitcoin", "not a valid"),
        (
            Account("segwit", with_version(XPUB_84, "049d7cb2"), "84h/0h/0h"),
            "bitcoin",
            "is a ypub",
        ),
        (
            Account("taproot", with_version(XPUB_84, "04b24746"), "86h/0h/0h"),
            "bitcoin",
            "zpub is a SegWit key",
        ),
        (Account("legacy", XPUB_84, "44h/0h/0h"), "bitcoin", "unknown account kind"),
    ],
)
def test_refused(account: Account, network: str, error: str) -> None:
    with pytest.raises(DescriptorError, match=error):
        compose(FINGERPRINT, (account,), network)


def test_a_master_key_is_not_an_account_key() -> None:
    master = str(root("bitcoin").as_public()).split("/")[0]
    with pytest.raises(DescriptorError, match="depth 0") as info:
        compose(FINGERPRINT, (Account("segwit", master, "84h/0h/0h"),), "bitcoin")
    assert "paste the account xpub" in str(info.value)


def test_a_private_key_is_refused_and_not_echoed() -> None:
    private = str(root("bitcoin").derive(bdk.DerivationPath("m/84h/0h/0h")))
    xprv = private.split("]")[1].split("/")[0]
    with pytest.raises(DescriptorError) as info:
        compose(FINGERPRINT, (Account("segwit", xprv, "84h/0h/0h"),), "bitcoin")
    assert "private key" in str(info.value) and "prv" not in str(info.value)


def test_prv_inside_a_public_key_is_not_a_private_key() -> None:
    """A random tpub at m/84h/0h/1h that contains "xPrV" (one in about 1,200
    do); it used to be refused as a private key."""
    tpub = (
        "tpubDCpWqCvWFCdgh5sXvPjxPrVwtMMoLGfrzWdyU2yodXDuQ3ityG8BsYJvSE7hrpTHYgF"
        "tNcnHS8csxianqn4hGVDTqUGfSdxKqSQqy6tw1mJ"
    )
    (desc,) = compose(FINGERPRINT, (Account("segwit", tpub, "84h/0h/1h"),), "regtest")
    assert tpub in desc


@pytest.mark.parametrize("fingerprint", ["", "73c5da0", "73c5da0g", "0x73c5da0a"])
def test_bad_fingerprint(fingerprint: str) -> None:
    with pytest.raises(DescriptorError, match="8 hexadecimal"):
        compose(fingerprint, (Account("segwit", XPUB_84, "84h/0h/0h"),), "bitcoin")


def test_each_kind_once_and_at_least_one() -> None:
    twice = (Account("segwit", XPUB_84, "84h/0h/0h"),) * 2
    with pytest.raises(DescriptorError, match="only once"):
        compose(FINGERPRINT, twice, "bitcoin")
    with pytest.raises(DescriptorError, match="at least one"):
        compose(FINGERPRINT, (), "bitcoin")


@pytest.mark.parametrize("text", ["m/84'/0'/0'", "84h/0h/0h", "86'/1'/0'"])
def test_a_path_in_the_key_field_is_named_as_a_path(text: str) -> None:
    with pytest.raises(DescriptorError, match="holds a path") as info:
        compose(FINGERPRINT, (Account("segwit", text, "84h/0h/0h"),), "regtest")
    assert "xpub o tpub" in info.value.text("es")
