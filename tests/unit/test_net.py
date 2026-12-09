"""Connection policy."""

from __future__ import annotations

from pathlib import Path

import pytest
from socks import socks_server
from test_cbf import public_descriptor

from thegreycow import datadir, net
from thegreycow.cbf import ChainError
from thegreycow.cli import EXIT_ERROR, EXIT_OK, main
from thegreycow.net import Plan, Route
from thegreycow.store import Store
from thegreycow.sync import ChainConfig, check_config, load_config, save_config

Capture = pytest.CaptureFixture[str]
TOR = ("127.0.0.1", 9050)
DESC = public_descriptor()


def no_tor() -> None:
    return None


def tor() -> tuple[str, int]:
    return TOR


@pytest.mark.parametrize(
    ("host", "local"),
    [
        ("127.0.0.1", True),
        ("::1", True),
        ("[::1]", True),
        ("10.1.2.3", True),
        ("172.16.0.1", True),
        ("172.32.0.1", False),
        ("192.168.1.10", True),
        ("169.254.1.1", True),
        ("fd00::1", True),
        ("::ffff:192.168.1.1", True),
        ("100.64.0.1", False),  # carrier-grade NAT is not the user's network
        ("8.8.8.8", False),
        ("localhost", True),
        ("umbrel.local", True),
        ("electrum.example.com", False),  # names are not resolved
        ("abc.onion", False),
    ],
)
def test_local(host: str, local: bool) -> None:
    assert net.is_local(host) is local


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("auto", "auto"),
        (" NONE ", "none"),
        ("127.0.0.1:9050", "127.0.0.1:9050"),
        ("[::1]:9050", "[::1]:9050"),
    ],
)
def test_proxies(text: str, expected: str) -> None:
    assert net.parse_proxy(text) == expected


@pytest.mark.parametrize("text", ["127.0.0.1", "::1", "localhost:9050", "tor", ""])
def test_bad_proxies(text: str) -> None:
    with pytest.raises(ChainError) as caught:
        net.parse_proxy(text)
    assert caught.value.key == "net_proxy"


@pytest.mark.parametrize(
    ("url", "setting", "clearnet", "probe", "expected"),
    [
        ("tcp://127.0.0.1:50001", "auto", False, tor, Plan(Route.LOCAL, None)),
        ("tcp://192.168.1.5:50001", "auto", False, tor, Plan(Route.LOCAL, None)),
        ("tcp://localhost:50001", "none", False, tor, Plan(Route.LOCAL, None)),
        ("ssl://e.example.com:50002", "auto", False, tor, Plan(Route.PROXY, TOR)),
        ("tcp://abc.onion:50001", "auto", False, tor, Plan(Route.PROXY, TOR)),
        ("ssl://e.example.com:50002", "auto", True, tor, Plan(Route.PROXY, TOR)),
        ("ssl://e.example.com:50002", "auto", True, no_tor, Plan(Route.CLEARNET, None)),
        ("ssl://e.example.com:50002", "none", True, tor, Plan(Route.CLEARNET, None)),
        # A proxy given by hand is used for everything, local or not.
        (
            "tcp://127.0.0.1:50001",
            "127.0.0.1:1080",
            False,
            no_tor,
            Plan(Route.PROXY, ("127.0.0.1", 1080)),
        ),
    ],
)
def test_electrum_plans(
    url: str, setting: str, clearnet: bool, probe: net.Prober, expected: Plan
) -> None:
    assert net.electrum_plan(url, setting, clearnet, probe) == expected


@pytest.mark.parametrize(
    ("url", "setting", "key"),
    [
        ("ssl://e.example.com:50002", "auto", "net_clearnet_refused"),
        ("ssl://8.8.8.8:50002", "none", "net_clearnet_refused"),
        ("tcp://abc.onion:50001", "auto", "net_onion_needs_tor"),
    ],
)
def test_electrum_refusals(url: str, setting: str, key: str) -> None:
    with pytest.raises(ChainError) as caught:
        net.electrum_plan(url, setting, False, no_tor)
    assert caught.value.key == key


def test_the_local_electrum_server_does_not_look_for_tor() -> None:
    def probe() -> None:
        raise AssertionError("probed")

    assert net.electrum_plan("tcp://127.0.0.1:50001", "auto", False, probe).route is (
        Route.LOCAL
    )


def fake_resolve(proxy: tuple[str, int], name: str) -> str | None:
    assert proxy == TOR
    return {
        "x49.seed.testnet4.wiz.biz": "203.0.113.1",
        "seed.testnet4.wiz.biz": "203.0.113.1",  # the same node, kept once
        "x849.seed.testnet4.bitcoin.sprovoost.nl": "203.0.113.2",
    }.get(name)


@pytest.mark.parametrize(
    ("peers", "setting", "probe", "expected"),
    [
        (("127.0.0.1",), "auto", tor, Plan(Route.LOCAL, None, ("127.0.0.1",))),
        (
            ("192.168.1.5:48333",),
            "none",
            tor,
            Plan(Route.LOCAL, None, ("192.168.1.5:48333",)),
        ),
        (
            ("203.0.113.9",),
            "auto",
            no_tor,
            Plan(Route.CLEARNET, None, ("203.0.113.9",)),
        ),
        ((), "auto", no_tor, Plan(Route.CLEARNET, None, ())),
        ((), "none", tor, Plan(Route.CLEARNET, None, ())),
        (("203.0.113.9",), "auto", tor, Plan(Route.PROXY, TOR, ("203.0.113.9",))),
        ((), "auto", tor, Plan(Route.PROXY, TOR, ("203.0.113.2", "203.0.113.1"))),
        (
            ("127.0.0.1",),
            "127.0.0.1:9050",
            no_tor,
            Plan(Route.PROXY, TOR, ("127.0.0.1",)),
        ),
    ],
)
def test_cbf_plans(
    peers: tuple[str, ...], setting: str, probe: net.Prober, expected: Plan
) -> None:
    got = net.cbf_plan(peers, "testnet4", setting, probe, fake_resolve)
    assert got == expected


def test_cbf_with_tor_refuses_local_and_remote_peers() -> None:
    with pytest.raises(ChainError) as caught:
        net.cbf_plan(("127.0.0.1", "203.0.113.9"), "testnet4", "auto", tor)
    assert caught.value.key == "net_mixed_peers"


def test_cbf_with_tor_and_no_seed_resolved() -> None:
    with pytest.raises(ChainError) as caught:
        net.cbf_plan((), "testnet4", "auto", tor, lambda proxy, name: None)
    assert caught.value.key == "net_no_seeds"


def test_seeds_ask_for_the_filter_nodes_first() -> None:
    asked: list[str] = []

    def resolve(proxy: tuple[str, int], name: str) -> None:
        asked.append(name)

    net.seed_peers("testnet4", TOR, resolve)
    # Each filter subdomain until it fails twice, then the bare seeds,
    # once each, because no subdomain answered.
    assert asked == [
        "x49.seed.testnet4.bitcoin.sprovoost.nl",
        "x49.seed.testnet4.bitcoin.sprovoost.nl",
        "x849.seed.testnet4.bitcoin.sprovoost.nl",
        "x849.seed.testnet4.bitcoin.sprovoost.nl",
        "x49.seed.testnet4.wiz.biz",
        "x49.seed.testnet4.wiz.biz",
        "x849.seed.testnet4.wiz.biz",
        "x849.seed.testnet4.wiz.biz",
        "seed.testnet4.bitcoin.sprovoost.nl",
        "seed.testnet4.wiz.biz",
    ]
    assert net.seed_peers("regtest", TOR, resolve) == ()


def test_seeds_ask_each_filter_subdomain_several_times() -> None:
    """What testnet4 gave through Tor on 2026-11-20: one address per
    answer, a different one on some circuits, and no answer from wiz.biz's
    subdomains. The bare seeds, whose nodes lacked filters, are left out."""
    answers = {
        "x49.seed.testnet4.bitcoin.sprovoost.nl": iter(
            ["2001:db8::1", "2001:db8::1", "2001:db8::2"] + ["2001:db8::1"] * 3
        ),
        "x849.seed.testnet4.bitcoin.sprovoost.nl": iter(["2001:db8::1"] * 6),
        "seed.testnet4.bitcoin.sprovoost.nl": iter(["192.0.2.9"]),
    }
    asked: list[str] = []

    def resolve(proxy: tuple[str, int], name: str) -> str | None:
        asked.append(name)
        return next(answers.get(name, iter(())), None)

    assert net.seed_peers("testnet4", TOR, resolve) == ("2001:db8::1", "2001:db8::2")
    assert asked.count("x49.seed.testnet4.bitcoin.sprovoost.nl") == net.RESOLVE_TRIES
    assert asked.count("x49.seed.testnet4.wiz.biz") == net.RESOLVE_MISSES
    assert "seed.testnet4.bitcoin.sprovoost.nl" not in asked


def test_seeds_stop_when_there_are_enough() -> None:
    count = iter(range(1000))

    def resolve(proxy: tuple[str, int], name: str) -> str:
        return f"198.51.100.{next(count)}"

    found = net.seed_peers("bitcoin", TOR, resolve)
    assert len(found) == net.SEED_PEERS_ENOUGH


def test_socks_resolve_and_probe_against_a_test_server() -> None:
    with socks_server({"seed.example": "198.51.100.7"}) as (port, seen):
        proxy = ("127.0.0.1", port)
        assert net.socks_resolve(proxy, "seed.example") == "198.51.100.7"
        assert net.socks_resolve(proxy, "nothing.example") is None
        assert net.probe_tor((1, port)) == proxy
    assert seen.resolves == ["seed.example", "nothing.example"]
    # A new username each time: Tor builds a new circuit for each.
    assert len(seen.users) == 2 and seen.users[0] != seen.users[1]
    assert seen.connects == []
    assert net.socks_resolve(proxy, "seed.example") is None  # closed
    assert net.probe_tor((port,)) is None


def test_warnings() -> None:
    assert net.warning_key(Route.CLEARNET, True) == "net_electrum_clearnet"
    assert net.warning_key(Route.CLEARNET, False) == "net_cbf_clearnet"
    assert net.warning_key(Route.PROXY, True) is None
    assert net.warning_key(None, False) is None


# Configuration


def test_proxy_and_permission_are_kept(tmp_path: Path) -> None:
    config = ChainConfig(
        (DESC,), "regtest", electrum="ssl://e.example.com:50002", clearnet=True
    )
    with Store.open_dir(tmp_path) as store:
        save_config(store, config)
        assert load_config(store) == config
        save_config(store, ChainConfig((DESC,), "regtest", proxy="127.0.0.1:9050"))
        got = load_config(store)
    assert got is not None and got.proxy == "127.0.0.1:9050" and not got.clearnet


def test_old_configurations_use_the_automatic_proxy(tmp_path: Path) -> None:
    with Store.open_dir(tmp_path) as store:
        store.set_json(
            "chain",
            {"descriptors": [DESC], "network": "regtest", "electrum": "tcp://x:1"},
        )
        got = load_config(store)
    assert got is not None and got.proxy == "auto" and not got.clearnet


@pytest.mark.parametrize(
    ("config", "key"),
    [
        (ChainConfig((DESC,), "regtest", proxy="tor"), "net_proxy"),
        (ChainConfig((DESC,), "regtest", clearnet=True), "net_clearnet_electrum_only"),
        (ChainConfig((DESC,), "regtest", electrum="tcp://"), "net_electrum_url"),
    ],
)
def test_bad_network_configurations(config: ChainConfig, key: str) -> None:
    with pytest.raises(ChainError) as caught:
        check_config(config)
    assert caught.value.key == key


def _init(path: Path, *extra: str) -> int:
    return main(
        ["init", str(path), "--descriptor", DESC, "--network", "regtest", *extra],
    )


def test_cli_net_shows_and_changes(tmp_path: Path, capsys: Capture) -> None:
    path = tmp_path / "w"
    assert _init(path, "--electrum", "ssl://e.example.com:50002") == EXIT_OK
    capsys.readouterr()
    assert main(["net", str(path), "--json"]) == EXIT_OK
    assert '"proxy": "auto"' in capsys.readouterr().out
    argv = ["net", str(path), "--proxy", "127.0.0.1:9150", "--allow-clearnet"]
    assert main(argv) == EXIT_OK
    assert "127.0.0.1:9150" in capsys.readouterr().out
    with Store.open_dir(path) as store:
        config = datadir.config_of(store)
    assert config.proxy == "127.0.0.1:9150" and config.clearnet
    assert main(["net", str(path), "--peer", "10.0.0.2"]) == EXIT_ERROR
    assert "--peer" in capsys.readouterr().err


def test_cli_net_peers_only_for_the_filters(tmp_path: Path, capsys: Capture) -> None:
    path = tmp_path / "w"
    assert _init(path, "--peer", "127.0.0.1") == EXIT_OK
    assert main(["net", str(path), "--no-peers"]) == EXIT_OK
    with Store.open_dir(path) as store:
        assert datadir.config_of(store).peers == ()
    capsys.readouterr()
    assert main(["net", str(path), "--allow-clearnet"]) == EXIT_ERROR
    assert "Electrum" in capsys.readouterr().err


def test_cli_init_refuses_a_bad_proxy(tmp_path: Path, capsys: Capture) -> None:
    assert _init(tmp_path / "w", "--proxy", "tor") == EXIT_ERROR
    assert "auto, none" in capsys.readouterr().err
    assert not (tmp_path / "w").exists()
