"""Plan of the trail cuts, exit criterion: a cut on regtest, with Bitcoin
Core's miner wallet as the service. The coin goes out with ``tgc
roundtrip send``
(signed by the test signer) and comes back to the reserved address."""

from __future__ import annotations

from pathlib import Path

from chains import Chain
from harness import BitcoinCore, WasabiWallet, wait_until

from thegreycow import cutdata
from thegreycow.core.cuts.cuts import CutQuality, status
from thegreycow.core.model.domain import CutKind
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.params import STANDARD
from thegreycow.store import Store
from thegreycow.sync import ChainSource, save_config, sync


def test_a_cut_goes_out_and_comes_back(
    core: BitcoinCore, tmp_path: Path, chain: Chain
) -> None:
    wasabi = WasabiWallet.create("dave", chain.name("cut"))
    core.send(wasabi.new_address(), 500_000)
    core.mine(1)
    wait_until(lambda: len(wasabi.unspent()) == 1, 120, "deposit")

    data = tmp_path / "data"
    config = chain.config(wasabi.descriptors(), 50)
    with Store.open_dir(data) as store:
        save_config(store, config)
        wait_until(lambda: len(sync(store).converted.wallet.unspent()) == 1, 90, "sync")
        (coin,) = store.load_wallet().unspent()
        store.upsert_label({"type": "output", "ref": coin, "label": "tgc:KYC:Kraken"})
        cutdata.configure(store, {"min_wait": 3})
        source = ChainSource(store, config)
        back_address = wasabi.new_address()
        cutdata.new_cut(store, source, "c1", CutKind.FEDIMINT, back_address)
        service = core.miner.call("getnewaddress", "", "bech32m")
        _report, built, amount = cutdata.send_to_cut(
            store, source, STANDARD, "c1", coin, service, 2, "es"
        )
    assert built is not None and amount < 500_000
    psbt = built.psbt
    for signer in wasabi.signers():
        signer.sign(psbt)
    assert wasabi.signers()[0].finalize_psbt(psbt)
    txid = core.node.call("sendrawtransaction", psbt.extract_tx().serialize().hex())
    core.mine(5)
    core.send(back_address, 321_000)
    core.mine(1)

    with Store.open_dir(data) as store:
        wait_until(
            lambda: len(sync(store).converted.wallet.unspent()) == 1, 90, "return"
        )
        wallet = store.load().wallet
    (cut,) = wallet.cuts
    st = status(wallet, cut)
    assert [o.tx for o in st.outgoing] == [txid]
    assert st.quality is CutQuality.STRONG, st
    (back,) = cut.returns
    g = AncestryGraph(wallet)
    assert {wallet.founder(f).provider for f in g.founders(back)} == {"Kraken"}
    assert g.ancestors(back) == frozenset()
