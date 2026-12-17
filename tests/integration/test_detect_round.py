"""Step 5: a real regtest round is detected with its k, then confirmed."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from harness import ELECTRUM_URL, BitcoinCore, WasabiWallet, run_round, wait_until

from thegreycow.core.model.domain import TxType
from thegreycow.store import CoinjoinStatus, Store
from thegreycow.sync import ChainConfig, save_config, sync


def test_round_is_detected_and_confirmed(core: BitcoinCore, tmp_path: Path) -> None:
    wallets = [WasabiWallet.create(d, f"detect-{d}") for d in ("alice", "bob", "carol")]
    for w in wallets:
        for _ in range(2):
            core.send(w.new_address(), 10_000_000)
    core.mine(1)
    for w in wallets:
        wait_until(lambda w=w: len(w.unspent()) == 2, 120, "deposits")  # type: ignore[misc]
    txid = run_round(core, wallets)
    raw = core.raw_tx(txid)
    amounts = Counter(round(o["value"] * 1e8) for o in raw["vout"])
    expected_k = {a: n for a, n in amounts.items() if n >= 2}

    data = tmp_path / "alice"
    with Store.open_dir(data) as store:
        save_config(
            store,
            ChainConfig(tuple(wallets[0].descriptors()), "regtest", ELECTRUM_URL),
        )

        def detected() -> bool:
            return txid in sync(store).converted.candidates

        wait_until(detected, 90, "the round in TheGreyCow")
        assert store.candidates()[txid].status is CoinjoinStatus.PENDING
        store.set_candidate(txid, CoinjoinStatus.CONFIRMED, "regtest")
        sync(store)
        cj = store.load().wallet.tx(txid)

    assert cj.type is TxType.COINJOIN
    assert cj.round is not None
    assert dict(cj.round.k) == expected_k
    own_in = len(cj.inputs)
    assert cj.round.foreign_inputs == len(raw["vin"]) - own_in
    wasabi_own = {
        f"{c['txid']}:{c['index']}" for c in wallets[0].unspent() if c["txid"] == txid
    }
    assert {o.id for o in cj.outputs} == wasabi_own
