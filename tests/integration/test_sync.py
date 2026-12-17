"""Step 4: a regtest wallet with deposits, a payment and a consolidation."""

from __future__ import annotations

from pathlib import Path

from chains import Chain
from harness import BitcoinCore, WasabiWallet, wait_until

from thegreycow.core.model.domain import TxType
from thegreycow.store import Store
from thegreycow.sync import save_config, sync


def test_sync_matches_the_wallet_history(
    core: BitcoinCore, tmp_path: Path, chain: Chain
) -> None:
    wasabi = WasabiWallet.create("bob", chain.name("sync"))
    d1 = core.send(wasabi.new_address(), 2_000_000)
    d2 = core.send(wasabi.new_address(), 3_000_000)
    core.mine(1)
    wait_until(lambda: len(wasabi.unspent()) == 2, 120, "deposits in Wasabi")

    pay_to = core.miner.call("getnewaddress")
    pay = wasabi.send(pay_to, 500_000, [(d1, _vout(core, d1, 2_000_000))])
    core.mine(1)
    wait_until(lambda: len(wasabi.unspent()) == 2, 120, "payment in Wasabi")
    coins = [(c["txid"], c["index"]) for c in wasabi.unspent()]
    total = sum(c["amount"] for c in wasabi.unspent())
    own = wasabi.new_address(label="consolidation")
    cons = wasabi.send(own, total, coins, subtract_fee=True)
    core.mine(1)

    data = tmp_path / "data"
    with Store.open_dir(data) as store:
        save_config(
            store,
            chain.config(wasabi.descriptors(), 50),
        )

        def synced() -> bool:
            report = sync(store)
            return len(report.converted.wallet.transactions) == 4

        wait_until(synced, 90, "electrs to index the history")
        wallet = store.load().wallet

    by_id = {tx.id: tx for tx in wallet.transactions}
    assert [tx.id for tx in wallet.transactions][2:] == [pay, cons]
    assert by_id[d1].type is TxType.RECEIVE and by_id[d2].type is TxType.RECEIVE
    payment = by_id[pay]
    assert payment.type is TxType.NORMAL
    assert payment.inputs == (f"{d1}:{_vout(core, d1, 2_000_000)}",)
    assert sorted((o.own, o.amount) for o in payment.outputs)[0] == (False, 500_000)
    assert [o.address for o in payment.outputs if not o.own] == [pay_to]
    consolidation = by_id[cons]
    assert consolidation.type is TxType.NORMAL
    assert len(consolidation.inputs) == 2
    assert [o.own for o in consolidation.outputs] == [True]
    assert wallet.tip_height == core.height()
    assert len(wallet.unspent()) == 1


def _vout(core: BitcoinCore, txid: str, amount: int) -> int:
    tx = core.raw_tx(txid)
    vouts = [o["n"] for o in tx["vout"] if round(o["value"] * 1e8) == amount]
    return int(vouts[0])
