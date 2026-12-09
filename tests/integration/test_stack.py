"""Step 1 of the v0.2 plan: the stack mines, Wasabi receives, Electrum sees it."""

from __future__ import annotations

import bdkpython as bdk
from harness import ELECTRUM_URL, BitcoinCore, WasabiWallet, wait_until


def test_wasabi_receives_and_electrum_sees_it(core: BitcoinCore) -> None:
    wasabi = WasabiWallet.create("alice", "stack")
    address = wasabi.new_address()
    txid = core.send(address, 1_234_567)
    core.mine(1)
    wait_until(lambda: any(c["txid"] == txid for c in wasabi.unspent()), 120, "Wasabi")

    segwit = wasabi.descriptors()[0]
    wallet = bdk.Wallet.create_from_two_path_descriptor(
        bdk.Descriptor(segwit, bdk.NetworkKind.TEST),
        bdk.Network.REGTEST,
        bdk.Persister.new_in_memory(),
    )
    client = bdk.ElectrumClient(ELECTRUM_URL)

    def seen() -> bool:
        request = wallet.start_full_scan().build()
        wallet.apply_update(client.full_scan(request, 30, 10, True))
        return any(str(u.outpoint.txid) == txid for u in wallet.list_unspent())

    wait_until(seen, 60, "Electrum")
    (utxo,) = [u for u in wallet.list_unspent() if str(u.outpoint.txid) == txid]
    assert utxo.txout.value.to_sat() == 1_234_567
