"""Calls to Wasabi's JSON-RPC that exclude coins from coinjoin (periphery).

TheGreyCow never connects to Wasabi: it prints these calls for the user to
run. The method is ``excludefromcoinjoin(txid, n, exclude)`` with positional
parameters (``WasabiJsonRpcService.cs``, Wasabi 2.8.5, commit ``86ea724``),
on the wallet's endpoint ``http://127.0.0.1:<port>/<wallet>``.
"""

from __future__ import annotations

import json
import shlex
from collections.abc import Sequence

DEFAULT_PORT = 37128
"""Wasabi's JSON-RPC port on mainnet."""
WALLET_PLACEHOLDER = "<cartera>"


def exclude_payload(txid: str, n: int, exclude: bool = True) -> dict[str, object]:
    return {
        "jsonrpc": "2.0",
        "id": "1",
        "method": "excludefromcoinjoin",
        "params": [txid, n, exclude],
    }


def curl_lines(
    outpoints: Sequence[tuple[str, int]],
    wallet: str | None = None,
    port: int = DEFAULT_PORT,
) -> list[str]:
    """One ``curl`` per coin, ready to paste in a shell."""
    url = f"http://127.0.0.1:{port}/{wallet or WALLET_PLACEHOLDER}"
    return [
        "curl -s --data-binary "
        + shlex.quote(json.dumps(exclude_payload(txid, n), separators=(",", ":")))
        + " "
        + shlex.quote(url)
        for txid, n in outpoints
    ]
