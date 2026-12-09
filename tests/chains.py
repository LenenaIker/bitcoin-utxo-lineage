"""The two chain sources of the regtest tests (plan v1.0, step 5)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import bdkpython as bdk
from harness import ELECTRUM_URL

from thegreycow.sync import DEFAULT_STOP_GAP, ChainConfig

CBF_PEER = "127.0.0.1:18444"
"""The node of the stack, which serves compact block filters."""


@dataclass(frozen=True)
class Chain:
    """How a test's data directory reads the chain: Electrum (electrs) or
    compact block filters from the node (plan v1.0, step 5)."""

    kind: str

    def config(
        self, descriptors: Sequence[str], stop_gap: int = DEFAULT_STOP_GAP
    ) -> ChainConfig:
        if self.kind == "electrum":
            return ChainConfig(tuple(descriptors), "regtest", ELECTRUM_URL, stop_gap)
        return ChainConfig(
            tuple(descriptors), "regtest", stop_gap=stop_gap, peers=(CBF_PEER,)
        )

    def init_args(self) -> list[str]:
        if self.kind == "electrum":
            return ["--electrum", ELECTRUM_URL]
        return ["--peer", CBF_PEER]

    def name(self, base: str) -> str:
        """Wasabi wallet names are unique per daemon."""
        return base if self.kind == "electrum" else f"{base}-cbf"


def public_descriptor() -> str:
    test = bdk.NetworkKind.TEST
    secret = bdk.DescriptorSecretKey(test, bdk.Mnemonic(bdk.WordCount.WORDS12), None)
    desc = bdk.Descriptor.new_bip84(secret, bdk.KeychainKind.EXTERNAL, test)
    text = str(desc)  # public, receive branch: .../0/*
    return text.split("#")[0].replace("/0/*", "/<0;1>/*")


def address(descriptor: str, index: int) -> str:
    desc = bdk.Descriptor(descriptor, bdk.NetworkKind.TEST)
    wallet = bdk.Wallet.create_from_two_path_descriptor(
        desc, bdk.Network.REGTEST, bdk.Persister.new_in_memory()
    )
    return str(wallet.peek_address(bdk.KeychainKind.EXTERNAL, index).address)
