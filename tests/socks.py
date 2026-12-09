"""A small SOCKS5 server for the tests: CONNECT (IPv4, IPv6 and names) and
Tor's RESOLVE, with what it was asked kept for the asserts."""

from __future__ import annotations

import ipaddress
import socket
import socketserver
import struct
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field


@dataclass
class Seen:
    connects: list[tuple[str, int]] = field(default_factory=list)
    resolves: list[str] = field(default_factory=list)
    users: list[str] = field(default_factory=list)
    """SOCKS usernames, when the client authenticates."""


def _read(s: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = s.recv(n - len(data))
        if not chunk:
            raise ConnectionError("closed")
        data += chunk
    return data


def _pipe(a: socket.socket, b: socket.socket) -> None:
    try:
        while chunk := a.recv(65536):
            b.sendall(chunk)
    except OSError:
        pass
    finally:
        for s in (a, b):
            with suppress(OSError):
                s.shutdown(socket.SHUT_RDWR)


@contextmanager
def socks_server(names: Mapping[str, str] | None = None) -> Iterator[tuple[int, Seen]]:
    """A server on 127.0.0.1 and a free port; ``names`` answers RESOLVE
    (a name not in it fails, as Tor does for a name without records)."""
    seen = Seen()
    table = dict(names or {})

    class Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            s: socket.socket = self.request
            try:
                _, count = _read(s, 2)
                methods = _read(s, count)
                if 2 in methods:
                    s.sendall(b"\x05\x02")
                    _read(s, 1)
                    user = _read(s, _read(s, 1)[0]).decode()
                    _read(s, _read(s, 1)[0])
                    seen.users.append(user)
                    s.sendall(b"\x01\x00")
                else:
                    s.sendall(b"\x05\x00")
                _, command, _, kind = _read(s, 4)
                if kind == 1:
                    host = str(ipaddress.IPv4Address(_read(s, 4)))
                elif kind == 4:
                    host = str(ipaddress.IPv6Address(_read(s, 16)))
                else:
                    host = _read(s, _read(s, 1)[0]).decode()
                (port,) = struct.unpack(">H", _read(s, 2))
            except (ConnectionError, OSError):
                return
            if command == 0xF0:
                seen.resolves.append(host)
                ip = table.get(host)
                if ip is None:
                    s.sendall(b"\x05\x04\x00\x01" + bytes(6))
                    return
                s.sendall(
                    b"\x05\x00\x00\x01" + ipaddress.IPv4Address(ip).packed + bytes(2)
                )
                return
            seen.connects.append((host, port))
            try:
                upstream = socket.create_connection((host, port), 5)
            except OSError:
                s.sendall(b"\x05\x05\x00\x01" + bytes(6))
                return
            s.sendall(b"\x05\x00\x00\x01" + bytes(6))
            other = threading.Thread(target=_pipe, args=(upstream, s), daemon=True)
            other.start()
            _pipe(s, upstream)
            other.join(5)
            upstream.close()

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        allow_reuse_address = True

    with Server(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_address[1], seen
        finally:
            server.shutdown()
