"""Descriptors from a fingerprint and account xpubs (``tgc init --xpub``).

Some wallets show no descriptors. Wasabi's *Wallet Info*, for instance, only
shows the master fingerprint and the account xpubs of SegWit and Taproot.
This module composes the two-path descriptors from those fields, so that a
data directory still stores plain public descriptors.

The key origin path is not in the xpub, and the fingerprint cannot prove it,
so it comes from a wallet preset (``WALLETS``) and can be overridden. A wrong
path still syncs (addresses come from the xpub), but the PSBT would carry a
wrong key origin and a signer would not recognise its keys. What can be
checked is checked: the depth and the child number of the xpub against the
path, and the network of the key.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass

from thegreycow.sync import NETWORKS, DescriptorError, parse_descriptor

KINDS: Mapping[str, tuple[str, int]] = {"segwit": ("wpkh", 84), "taproot": ("tr", 86)}
"""Account kind: descriptor function and BIP-44 purpose."""

WALLETS = ("standard", "wasabi")
"""Wallet presets for the key origin path."""

_WASABI_COIN_TYPE: Mapping[str, int] = {
    "bitcoin": 0,
    "regtest": 0,
    "testnet4": 1,
    "signet": 1,
}
"""Wasabi 2.8.5, ``KeyManager.GetAccountKeyPath`` (commit 86ea724): coin type
0 on mainnet and regtest, 1 on testnet4 and signet, no account on testnet3."""

_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_HARDENED = 0x8000_0000

# Version bytes (SLIP-132). Single-key native SegWit ones are re-encoded as
# xpub/tpub, which is what descriptors use; the others would give other
# addresses with ``wpkh`` or ``tr`` and are refused.
_XPUB = bytes.fromhex("0488b21e")
_TPUB = bytes.fromhex("043587cf")
_VERSIONS: Mapping[bytes, tuple[str, bool, str | None]] = {
    _XPUB: ("xpub", True, None),
    _TPUB: ("tpub", False, None),
    bytes.fromhex("04b24746"): ("zpub", True, "segwit"),
    bytes.fromhex("045f1cf6"): ("vpub", False, "segwit"),
}
_REFUSED: Mapping[bytes, str] = {
    bytes.fromhex("049d7cb2"): "ypub",
    bytes.fromhex("044a5262"): "upub",
    bytes.fromhex("0295b43f"): "Ypub",
    bytes.fromhex("02aa7ed3"): "Zpub",
    bytes.fromhex("024289ef"): "Upub",
    bytes.fromhex("02575483"): "Vpub",
}
_FINGERPRINT = re.compile(r"[0-9a-fA-F]{8}")
_STEP = re.compile(r"(\d+)(['hH]?)")
_LOOKS_LIKE_PATH = re.compile(r"(m/)?\d+['hH]?(/\d+['hH]?)*")


@dataclass(frozen=True)
class Account:
    """One account to compose: its kind (``KINDS``), xpub and origin path."""

    kind: str
    xpub: str
    path: str


def account_path(wallet: str, kind: str, network: str) -> str:
    """The origin path of an account in a wallet preset, like ``84h/0h/0h``."""
    if wallet not in WALLETS:
        raise DescriptorError(
            "desc_unknown_wallet", wallet=wallet, wallets=", ".join(WALLETS)
        )
    if kind not in KINDS:
        raise DescriptorError("desc_unknown_kind", kind=kind)
    if network not in NETWORKS:
        raise DescriptorError("desc_unknown_network", network=network)
    purpose = KINDS[kind][1]
    if wallet == "standard":
        coin = 0 if network == "bitcoin" else 1
    elif network in _WASABI_COIN_TYPE:
        coin = _WASABI_COIN_TYPE[network]
    else:
        raise DescriptorError("desc_wasabi_network", network=network)
    return f"{purpose}h/{coin}h/0h"


def compose(
    fingerprint: str, accounts: tuple[Account, ...], network: str
) -> tuple[str, ...]:
    """The public two-path descriptors of the accounts, checked like the ones
    given to ``tgc init --descriptor``."""
    if not accounts:
        raise DescriptorError("desc_no_xpub")
    kinds = [a.kind for a in accounts]
    if len(set(kinds)) != len(kinds):
        raise DescriptorError("desc_kind_twice")
    fp = _fingerprint(fingerprint)
    return tuple(_compose_one(fp, a, network) for a in accounts)


def _compose_one(fingerprint: str, account: Account, network: str) -> str:
    if account.kind not in KINDS:
        raise DescriptorError("desc_unknown_kind", kind=account.kind)
    function = KINDS[account.kind][0]
    steps = _path(account.path)
    xpub = _xpub(account.xpub.strip(), account.kind, network, steps)
    path = "/".join(_step_text(s) for s in steps)
    text = f"{function}([{fingerprint}/{path}]{xpub}/<0;1>/*)"
    return str(parse_descriptor(text, network))


def _fingerprint(text: str) -> str:
    text = text.strip()
    if not _FINGERPRINT.fullmatch(text):
        raise DescriptorError("desc_fingerprint")
    return text.lower()


def _path(text: str) -> tuple[int, ...]:
    text = text.strip()
    text = text[2:] if text.startswith("m/") else text
    steps = []
    for part in text.split("/"):
        match = _STEP.fullmatch(part)
        if not match or int(match[1]) >= _HARDENED:
            raise DescriptorError("desc_path", path=text)
        steps.append(int(match[1]) + (_HARDENED if match[2] else 0))
    return tuple(steps)


def _step_text(step: int) -> str:
    return f"{step - _HARDENED}h" if step >= _HARDENED else str(step)


def _xpub(text: str, kind: str, network: str, steps: tuple[int, ...]) -> str:
    """The key as xpub or tpub, after checking it against the path."""
    # Only the prefix: four letters like "xPrV" also turn up inside about one
    # public key in 1,200 by chance.
    if re.match(r"[xtuvyz]prv", text, re.IGNORECASE):
        raise DescriptorError("desc_private_key")
    if _LOOKS_LIKE_PATH.fullmatch(text):
        raise DescriptorError("desc_xpub_is_path", kind=kind, text=text)
    raw = _b58check_decode(text)
    if raw is None or len(raw) != 78:
        raise DescriptorError("desc_bad_xpub", kind=kind)
    version = raw[:4]
    if version in _REFUSED:
        raise DescriptorError("desc_refused", kind=kind, name=_REFUSED[version])
    if version not in _VERSIONS:
        raise DescriptorError("desc_bad_xpub", kind=kind)
    name, mainnet, only_for = _VERSIONS[version]
    if only_for is not None and only_for != kind:
        raise DescriptorError("desc_segwit_only", kind=kind, name=name)
    if mainnet and network != "bitcoin":
        raise DescriptorError("desc_key_main", kind=kind, name=name, network=network)
    if not mainnet and network == "bitcoin":
        raise DescriptorError("desc_key_test", kind=kind, name=name)
    depth, child = raw[4], int.from_bytes(raw[9:13], "big")
    path = "/".join(_step_text(s) for s in steps)
    if depth != len(steps):
        raise DescriptorError(
            "desc_depth", kind=kind, depth=depth, path=path, steps=len(steps)
        )
    if child != steps[-1]:
        raise DescriptorError(
            "desc_child",
            kind=kind,
            child=_step_text(child),
            path=path,
            last=_step_text(steps[-1]),
        )
    return _b58check_encode((_XPUB if mainnet else _TPUB) + raw[4:])


def _b58check_decode(text: str) -> bytes | None:
    number = 0
    for char in text:
        index = _ALPHABET.find(char)
        if index < 0:
            return None
        number = number * 58 + index
    zeros = len(text) - len(text.lstrip("1"))
    body = number.to_bytes((number.bit_length() + 7) // 8, "big")
    data = b"\0" * zeros + body
    payload, checksum = data[:-4], data[-4:]
    if len(data) < 4 or _checksum(payload) != checksum:
        return None
    return payload


def _b58check_encode(payload: bytes) -> str:
    data = payload + _checksum(payload)
    number = int.from_bytes(data, "big")
    chars = []
    while number:
        number, rest = divmod(number, 58)
        chars.append(_ALPHABET[rest])
    zeros = len(data) - len(data.lstrip(b"\0"))
    return "1" * zeros + "".join(reversed(chars))


def _checksum(payload: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
