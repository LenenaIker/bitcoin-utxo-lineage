"""Both chain sources through a SOCKS5 proxy on regtest (plan v1.0, step 6).

The proxy is the test server of ``tests/socks.py``, given by hand, so it is
used even for the local services of the stack. It records every CONNECT."""

from __future__ import annotations

from pathlib import Path

import pytest
from chains import CBF_PEER, address, public_descriptor
from harness import ELECTRUM_URL, BitcoinCore
from socks import socks_server

from thegreycow.net import Route
from thegreycow.store import Store
from thegreycow.sync import ChainConfig, save_config, sync


def _sync(path: Path, config: ChainConfig) -> tuple[Route | None, set[str]]:
    with Store.open_dir(path) as store:
        save_config(store, config)
        report = sync(store)
    return report.route, {t.id for t in report.converted.wallet.transactions}


@pytest.mark.parametrize("source", ["electrum", "cbf"])
def test_the_chain_through_a_proxy(
    source: str, core: BitcoinCore, tmp_path: Path
) -> None:
    desc = public_descriptor()
    txid = core.send(address(desc, 0), 300_000)
    core.mine(1)
    with socks_server() as (port, seen):
        proxy = f"127.0.0.1:{port}"
        if source == "electrum":
            config = ChainConfig((desc,), "regtest", ELECTRUM_URL, proxy=proxy)
            target = ("127.0.0.1", 50001)
        else:
            config = ChainConfig((desc,), "regtest", peers=(CBF_PEER,), proxy=proxy)
            target = ("127.0.0.1", 18444)
        route, found = _sync(tmp_path / source, config)
    assert route is Route.PROXY
    assert target in seen.connects
    assert {c for c in seen.connects} == {target}
    if source == "cbf":
        assert txid in found


def test_local_services_go_direct_with_the_automatic_proxy(
    core: BitcoinCore, tmp_path: Path
) -> None:
    route, _ = _sync(
        tmp_path / "auto",
        ChainConfig((public_descriptor(),), "regtest", peers=(CBF_PEER,)),
    )
    assert route is Route.LOCAL
