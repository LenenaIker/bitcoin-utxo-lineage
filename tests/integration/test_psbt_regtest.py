"""Step 8: select, build the PSBT, sign it with the test signer, broadcast."""

from __future__ import annotations

from pathlib import Path

import pytest
from chains import Chain
from harness import BitcoinCore, WasabiWallet, wait_until

from thegreycow.core.privacy.params import STANDARD
from thegreycow.core.select import SpendRequest, select_coins
from thegreycow.core.select.fees import ScriptType, descriptor_type
from thegreycow.psbt import build
from thegreycow.store import Store
from thegreycow.sync import ChainSource, save_config, sync


@pytest.mark.parametrize(
    ("address_type", "change"),
    [("bech32", ScriptType.P2WPKH), ("bech32m", ScriptType.P2TR)],
)
def test_selected_psbt_is_signed_and_broadcast(
    core: BitcoinCore,
    tmp_path: Path,
    address_type: str,
    change: ScriptType,
    chain: Chain,
) -> None:
    """The change takes the payment's script type."""
    wasabi = WasabiWallet.create("carol", chain.name(f"psbt-{address_type}"))
    for amount in (400_000, 700_000):
        core.send(wasabi.new_address(), amount)
    core.send(wasabi.new_address(taproot=True), 900_000)
    core.mine(1)
    wait_until(lambda: len(wasabi.unspent()) == 3, 120, "deposits")

    data = tmp_path / "data"
    config = chain.config(wasabi.descriptors(), 50)
    with Store.open_dir(data) as store:
        save_config(store, config)
        wait_until(lambda: len(sync(store).converted.wallet.unspent()) == 3, 90, "sync")
        wallet = store.load_wallet()
        for coin in wallet.unspent():
            store.upsert_label(
                {"type": "output", "ref": coin, "label": "tgc:KYC:Kraken"}
            )
        wallet = store.load().wallet

    destination = core.miner.call("getnewaddress", "", address_type)
    request = SpendRequest(
        amount=1_500_000,
        feerate=2,
        destination=destination,
        change_types=tuple(descriptor_type(d) for d in config.descriptors),
    )
    selection = select_coins(wallet, STANDARD, request)
    best = selection.proposals[0]
    assert len(best.coins) == 2  # two coins: 1.5M needs at least two of them
    assert best.fees.has_change and best.fees.change_type == change

    with Store.open_dir(data) as store:
        source = ChainSource(store, config)
        built = build(source, best.coins, destination, 1_500_000, best.fees)
    psbt = built.psbt
    for signer in wasabi.signers():
        signer.sign(psbt)
    assert wasabi.signers()[0].finalize_psbt(psbt)
    txid = core.node.call("sendrawtransaction", psbt.extract_tx().serialize().hex())
    assert txid == built.txid
    core.mine(1)

    with Store.open_dir(data) as store:
        wait_until(
            lambda: txid in {t.id for t in sync(store).converted.wallet.transactions},
            90,
            "spend",
        )
        spent = store.load_wallet().tx(txid)
    assert set(spent.inputs) == set(best.coins)
    assert [o.amount for o in spent.outputs if not o.own] == [1_500_000]
    (own,) = [o for o in spent.outputs if o.own]
    assert own.amount == built.change
    assert own.address is not None
    assert own.address.startswith("bcrt1p" if change is ScriptType.P2TR else "bcrt1q")
