"""Connection policy: when the chain is read through Tor.

- ``proxy`` is ``auto`` (Tor on 127.0.0.1:9050 or 9150, when it answers),
  ``none`` or ``IP:PORT``. Tor is never started here.
- Whether a host is local is decided without resolving it: loopback,
  private, link-local and IPv6 ULA addresses, ``localhost`` and ``*.local``.
- The automatic proxy is not used for local hosts (Tor cannot reach them).
  A proxy given by hand is used for everything.
- Electrum: local, direct; remote, through the proxy; remote without a
  proxy, only with the ``clearnet`` permission of the data directory.
- Compact filters: through the proxy when there is one, with the DNS seeds
  resolved by Tor (``RESOLVE``), since bip157 0.6.3 resolves them with the
  system; without one, directly, with a warning. Tor gives one address per
  name, so each filter subdomain is asked several times, each time with a
  new SOCKS username: Tor builds a new circuit for it and another exit
  answers (one address per name means each subdomain is asked several times).

Nothing here talks to anything but the local proxy.
"""

from __future__ import annotations

import ipaddress
import secrets
import socket
import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit

from thegreycow.cbf import ChainError, parse_peer

AUTO = "auto"
NONE = "none"
TOR_PORTS: tuple[int, ...] = (9050, 9150)
"""The Tor service and Tor Browser."""
PROBE_TIMEOUT = 1.0
RESOLVE_TIMEOUT = 30.0

SEEDS: dict[str, tuple[str, ...]] = {
    # bip157 0.6.3, src/network/dns.rs.
    "bitcoin": (
        "seed.bitcoin.sipa.be",
        "dnsseed.bluematt.me",
        "dnsseed.bitcoin.dashjr.org",
        "seed.bitcoinstats.com",
        "seed.bitcoin.jonasschnelli.ch",
        "seed.btc.petertodd.org",
        "seed.bitcoin.sprovoost.nl",
        "dnsseed.emzy.de",
        "seed.bitcoin.wiz.biz",
    ),
    "testnet": (
        "testnet-seed.bitcoin.jonasschnelli.ch",
        "seed.tbtc.petertodd.org",
        "seed.testnet.bitcoin.sprovoost.nl",
        "testnet-seed.bluematt.me",
    ),
    "testnet4": (
        "seed.testnet4.bitcoin.sprovoost.nl",
        "seed.testnet4.wiz.biz",
    ),
    "signet": (
        "seed.dlsouza.lol",
        "seed.signet.bitcoin.sprovoost.nl",
        "seed.signet.achownodes.xyz",
    ),
    "regtest": (),
}
SERVICE_PREFIXES = ("x49", "x849")
"""Seed subdomains for nodes with compact filters (bip157's own)."""
RESOLVE_TRIES = 6
"""Times each filter subdomain is asked, each through a new circuit."""
RESOLVE_MISSES = 2
"""A subdomain that fails this many times in a row is not asked again."""
SEED_PEERS_ENOUGH = 8
"""Stop asking once this many different addresses were found."""


class Route(StrEnum):
    """How a sync reaches the chain."""

    LOCAL = "local"
    PROXY = "proxy"
    CLEARNET = "clearnet"


@dataclass(frozen=True)
class Plan:
    route: Route
    proxy: tuple[str, int] | None
    peers: tuple[str, ...] = ()


def warning_key(route: Route | None, electrum: bool) -> str | None:
    """The message for a sync that went without Tor to a remote host."""
    if route is not Route.CLEARNET:
        return None
    return "net_electrum_clearnet" if electrum else "net_cbf_clearnet"


Prober = Callable[[], tuple[str, int] | None]
Resolver = Callable[[tuple[str, int], str], str | None]


def parse_proxy(text: str) -> str:
    """``auto``, ``none`` or ``IP:PORT`` (normalized); the port is needed."""
    text = text.strip()
    if text.lower() in (AUTO, NONE):
        return text.lower()
    has_port = "]:" in text if text.startswith("[") else text.count(":") == 1
    try:
        ip, port = parse_peer(text, "bitcoin")
    except ChainError:
        has_port = False
    if not has_port:
        raise ChainError("net_proxy", proxy=text)
    return format_address(ip, port)


def format_address(ip: str, port: int) -> str:
    return f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"


def is_local(host: str) -> bool:
    """Loopback, private or link-local, without resolving names."""
    host = host.strip("[]").lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_link_local:
        return True
    if isinstance(ip, ipaddress.IPv4Address):
        return any(ip in ipaddress.ip_network(n) for n in _PRIVATE_V4)
    return ip in ipaddress.ip_network("fc00::/7")


_PRIVATE_V4 = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")


def electrum_host(url: str) -> str:
    """The host of ``tcp://host:port`` or ``ssl://host:port``."""
    parts = urlsplit(url if "://" in url else f"tcp://{url}")
    if not parts.hostname:
        raise ChainError("net_electrum_url", url=url)
    return parts.hostname


def probe_tor(ports: Sequence[int] = TOR_PORTS) -> tuple[str, int] | None:
    """The first local port that answers the SOCKS5 greeting."""
    for port in ports:
        try:
            with socket.create_connection(("127.0.0.1", port), PROBE_TIMEOUT) as s:
                s.settimeout(PROBE_TIMEOUT)
                s.sendall(b"\x05\x01\x00")
                if _read(s, 2) == b"\x05\x00":
                    return "127.0.0.1", port
        except OSError:
            continue
    return None


def _given(setting: str) -> tuple[str, int] | None:
    """The proxy given by hand, if any."""
    if setting in (AUTO, NONE):
        return None
    return parse_peer(setting, "bitcoin")


def electrum_plan(
    url: str, setting: str, clearnet: bool, probe: Prober = probe_tor
) -> Plan:
    """Direct to a local server, through the proxy, or refused."""
    host = electrum_host(url)
    given = _given(setting)
    if given is not None:
        return Plan(Route.PROXY, given)
    if is_local(host):
        return Plan(Route.LOCAL, None)
    tor = probe() if setting == AUTO else None
    if tor is not None:
        return Plan(Route.PROXY, tor)
    if host.endswith(".onion"):
        raise ChainError("net_onion_needs_tor", url=url)
    if not clearnet:
        raise ChainError("net_clearnet_refused", url=url)
    return Plan(Route.CLEARNET, None)


def cbf_plan(
    peers: Sequence[str],
    network: str,
    setting: str,
    probe: Prober = probe_tor,
    resolve: Resolver | None = None,
) -> Plan:
    """The proxy and the peers of a compact filter sync."""
    local = [is_local(parse_peer(p, network)[0]) for p in peers]
    all_local = bool(peers) and all(local)
    proxy = _given(setting)
    if proxy is None:
        tor = probe() if setting == AUTO and not all_local else None
        if tor is None:
            route = Route.LOCAL if all_local else Route.CLEARNET
            return Plan(route, None, tuple(peers))
        if any(local):
            raise ChainError("net_mixed_peers")
        proxy = tor
    if peers:
        return Plan(Route.PROXY, proxy, tuple(peers))
    found = seed_peers(network, proxy, resolve or socks_resolve)
    if not found:
        raise ChainError("net_no_seeds")
    return Plan(Route.PROXY, proxy, found)


def seed_peers(
    network: str, proxy: tuple[str, int], resolve: Resolver
) -> tuple[str, ...]:
    """The addresses Tor gives for the compact filter subdomains of the
    seeds of ``network``, each once; the seeds themselves only when no
    subdomain answers (their nodes seldom serve filters, and the node gives
    up when it cannot keep enough peers with them)."""
    found: list[str] = []
    for seed in SEEDS[network]:
        for prefix in SERVICE_PREFIXES:
            _ask(f"{prefix}.{seed}", RESOLVE_TRIES, proxy, resolve, found)
            if len(found) >= SEED_PEERS_ENOUGH:
                return tuple(found)
    if not found:
        for seed in SEEDS[network]:
            _ask(seed, 1, proxy, resolve, found)
    return tuple(found)


def _ask(
    name: str,
    tries: int,
    proxy: tuple[str, int],
    resolve: Resolver,
    found: list[str],
) -> None:
    misses = 0
    for _ in range(tries):
        ip = resolve(proxy, name)
        if ip is None:
            misses += 1
            if misses >= RESOLVE_MISSES:
                return
            continue
        misses = 0
        if ip not in found:
            found.append(ip)
            if len(found) >= SEED_PEERS_ENOUGH:
                return


def socks_resolve(proxy: tuple[str, int], name: str) -> str | None:
    """Tor's ``RESOLVE`` SOCKS command: Tor's exit looks up ``name`` and
    returns one address. ``None`` when it fails.

    It authenticates with a random username: Tor isolates circuits by
    SOCKS credentials (``IsolateSOCKSAuth``, on by default), so each call
    goes out through a new circuit. A proxy that does not ask for
    credentials is used without them."""
    encoded = name.encode("idna")
    request = (
        b"\x05\xf0\x00\x03" + bytes([len(encoded)]) + encoded + struct.pack(">H", 0)
    )
    user = secrets.token_hex(8).encode()
    try:
        with socket.create_connection(proxy, PROBE_TIMEOUT) as s:
            s.settimeout(RESOLVE_TIMEOUT)
            s.sendall(b"\x05\x02\x00\x02")
            method = _read(s, 2)
            if method == b"\x05\x02":
                s.sendall(b"\x01" + bytes([len(user)]) + user + b"\x01x")
                if _read(s, 2) != b"\x01\x00":
                    return None
            elif method != b"\x05\x00":
                return None
            s.sendall(request)
            head = _read(s, 4)
            if len(head) < 4 or head[1] != 0:
                return None
            if head[3] == 1:
                ip = str(ipaddress.IPv4Address(_read(s, 4)))
            elif head[3] == 4:
                ip = str(ipaddress.IPv6Address(_read(s, 16)))
            else:
                return None
            _read(s, 2)
            return ip
    except (OSError, ValueError):
        return None


def _read(s: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = s.recv(n - len(data))
        if not chunk:
            break
        data += chunk
    return data
