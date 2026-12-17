"""The anonset memo on a history of remixes and merges.

Each level remixes two coins into four blind outputs and merges them in
pairs, so every merge adds an override for its round. The memo used to key
on every override coming from above, and grew by a factor of two a level
(786 424 entries and 4.5 s at 16 levels); it must grow linearly."""

from __future__ import annotations

from typing import Any

from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.privacy.anonset import AnonsetEngine, Observer
from thegreycow.core.privacy.params import STANDARD
from thegreycow.wallet_file import parse


def remixes_and_merges(levels: int) -> dict[str, Any]:
    txs: list[dict[str, Any]] = [
        {
            "id": f"d{i}",
            "type": "receive",
            "outputs": [{"id": coin, "amount": 210_000, "founder": "K1"}],
        }
        for i, coin in enumerate(("a0", "b0"))
    ]
    a, b = "a0", "b0"
    for i in range(levels):
        blind = [f"{x}{i}" for x in "xyzw"]
        txs.append(
            {
                "id": f"cj{i}",
                "type": "coinjoin",
                "k": {100_000: 50},
                "foreign_inputs": 49,
                "inputs": [a, b],
                "outputs": [{"id": c, "amount": 100_000} for c in blind],
            }
        )
        for name, pair, out in (("n", blind[:2], "p"), ("m", blind[2:], "r")):
            txs.append(
                {
                    "id": f"{name}{i}",
                    "type": "normal",
                    "inputs": pair,
                    "outputs": [
                        {"id": f"{out}{i}", "amount": 100_000},
                        {"id": f"{out}{i}c", "amount": 99_000},
                    ],
                }
            )
        a, b = f"p{i}", f"r{i}"
    return {
        "founders": [{"id": "K1", "class": "KYC", "provider": "Kraken"}],
        "transactions": txs,
    }


def memo_size(levels: int) -> int:
    wallet = parse(remixes_and_merges(levels)).wallet
    engine = AnonsetEngine(AncestryGraph(wallet), STANDARD)
    last = [f"p{levels - 1}", f"r{levels - 1}"]
    assert engine.merged_anonset(last, Observer.CHAIN) >= 1
    return len(engine._memo)


def test_the_memo_grows_linearly_with_remixes_and_merges() -> None:
    small, large = memo_size(8), memo_size(16)
    # Linear: 8 more levels add about 8 times what one level adds (80
    # entries). The old memo went from 3 064 to 786 424.
    assert large - small <= 8 * (small // 8 + 5)
