"""TheGreyCow against Wasabi on regtest.

``compare_coins``: for every coin of the observed Wasabi wallet, the anonset
of TheGreyCow's worst observer next to Wasabi's ``anonymityScore``. The exit
criterion is ``A(TheGreyCow) <= A(Wasabi)`` within the scenarios' 1 %
tolerance.

``round_stats``: ground truth of each round, which only regtest gives,
because every participant is one of our wallets: outputs per denomination,
how many wallets got two or more of a denomination (``k_par``, rule b) and,
for remixes, how many equal outputs of an earlier round entered each later
round (the intersection, rule c).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from harness import BitcoinCore, WasabiWallet

from thegreycow.core.model.domain import Wallet
from thegreycow.core.model.genome import genome
from thegreycow.core.privacy.anonset import OBSERVERS
from thegreycow.core.privacy.params import Profile

TOLERANCE = 0.01
"""Same relative tolerance as the scenario fixtures."""


@dataclass(frozen=True)
class CoinRow:
    coin: str
    amount: int
    spent: bool
    wasabi: float
    """Wasabi's ``anonymityScore``."""
    chain: float
    recipient: float
    reference: float
    """TheGreyCow's own estimate of Wasabi's BlockchainAnalyzer."""
    blind_hops: int
    toxic: bool

    @property
    def worst(self) -> float:
        return min(self.chain, self.recipient)

    @property
    def ok(self) -> bool:
        return self.worst <= self.wasabi * (1 + TOLERANCE) + 1e-9


def compare_coins(
    observed: WasabiWallet,
    wallet: Wallet,
    profile: Profile,
    before_spend: Mapping[str, Mapping[str, float]] | None = None,
) -> tuple[list[CoinRow], list[str]]:
    """Rows for the coins both sides know, and the coins only Wasabi knows.

    Wasabi rewrites the score of a coin when it spends it (to 1 in a payment,
    to the result of the merge in a consolidation), so a spent coin is
    compared with the last score it had while unspent: the latest snapshot
    in ``before_spend`` (stage -> coin -> score, in order) where it appears
    and was not yet spent.
    """
    outputs = wallet.outputs()
    rows: list[CoinRow] = []
    missing: list[str] = []
    for c in observed.coins():
        coin = f"{c['txid']}:{c['index']}"
        if coin not in outputs or not outputs[coin][1].own:
            missing.append(coin)
            continue
        gen = genome(wallet, coin, profile)
        score = float(c["anonymityScore"])
        if c.get("spentBy") is not None and before_spend:
            spender = str(c["spentBy"])
            for stage in before_spend.values():
                if coin in stage and not _spent_before(spender, stage):
                    score = stage[coin]
        rows.append(
            CoinRow(
                coin=coin,
                amount=int(c["amount"]),
                spent=c.get("spentBy") is not None,
                wasabi=score,
                chain=gen.anonset[str(OBSERVERS[0])],
                recipient=gen.anonset[str(OBSERVERS[1])],
                reference=gen.wasabi_anonset,
                blind_hops=gen.blind_hops,
                toxic=gen.toxic,
            )
        )
    return rows, missing


def _spent_before(spender: str, stage: Mapping[str, float]) -> bool:
    """A stage lists the outputs of the spender once the spend happened."""
    return any(coin.startswith(f"{spender}:") for coin in stage)


def ownership(wallets: Iterable[WasabiWallet]) -> dict[str, str]:
    """``txid:vout`` -> wallet name, for every coin any of our wallets had."""
    owner: dict[str, str] = {}
    for w in wallets:
        for c in w.coins():
            owner[f"{c['txid']}:{c['index']}"] = w.name
    return owner


@dataclass(frozen=True)
class RoundStats:
    txid: str
    inputs: int
    outputs: int
    k: Mapping[int, int]
    """Outputs per repeated amount."""
    wallets_per_den: Mapping[int, Mapping[str, int]]
    """Per denomination, outputs of each wallet."""
    k_pair: Mapping[int, int]
    """Per denomination, wallets with two or more outputs of it."""
    remixed_from: Mapping[str, Mapping[str, int]]
    """Inputs that are equal outputs of an earlier round: round -> wallet -> n."""


def round_stats(
    core: BitcoinCore, txids: Sequence[str], owner: Mapping[str, str]
) -> list[RoundStats]:
    stats: list[RoundStats] = []
    equal_outputs: dict[str, set[str]] = {}
    for txid in txids:
        raw = core.raw_tx(txid)
        amounts = [round(o["value"] * 1e8) for o in raw["vout"]]
        counts = Counter(amounts)
        k = {a: n for a, n in sorted(counts.items()) if n >= 2}
        per_den: dict[int, Counter[str]] = defaultdict(Counter)
        for vout, amount in enumerate(amounts):
            if amount in k:
                per_den[amount][owner.get(f"{txid}:{vout}", "?")] += 1
        remixed: dict[str, Counter[str]] = defaultdict(Counter)
        for i in raw["vin"]:
            ref = f"{i['txid']}:{i['vout']}"
            for earlier, refs in equal_outputs.items():
                if ref in refs:
                    remixed[earlier][owner.get(ref, "?")] += 1
        stats.append(
            RoundStats(
                txid=txid,
                inputs=len(raw["vin"]),
                outputs=len(amounts),
                k=k,
                wallets_per_den={a: dict(c) for a, c in per_den.items()},
                k_pair={
                    a: sum(1 for n in c.values() if n >= 2) for a, c in per_den.items()
                },
                remixed_from={r: dict(c) for r, c in remixed.items()},
            )
        )
        equal_outputs[txid] = {f"{txid}:{v}" for v, a in enumerate(amounts) if a in k}
    return stats


def intersections(stats: Sequence[RoundStats]) -> list[dict[str, Any]]:
    """Rule c: two later rounds that both remix equal outputs of an earlier one.

    ``common`` are the wallets whose outputs of the earlier round entered both
    later rounds. With a single common wallet, intersecting the two rounds'
    inputs singles it out, which is what the pessimistic rule c assumes.
    """
    result = []
    for i, first in enumerate(stats):
        for second in stats[i + 1 :]:
            shared = set(first.remixed_from) & set(second.remixed_from)
            for source in sorted(shared):
                in_first = set(first.remixed_from[source])
                in_second = set(second.remixed_from[source])
                result.append(
                    {
                        "earlier": source,
                        "later": [first.txid, second.txid],
                        "wallets_in_first": sorted(in_first),
                        "wallets_in_second": sorted(in_second),
                        "common": sorted(in_first & in_second),
                    }
                )
    return result


def k_pair_ratios(stats: Sequence[RoundStats]) -> list[dict[str, Any]]:
    """Rule b: true ``k_par`` against ``k`` and the number of participants."""
    rows = []
    for s in stats:
        for den, k in s.k.items():
            wallets = s.wallets_per_den.get(den, {})
            rows.append(
                {
                    "round": s.txid,
                    "denomination": den,
                    "k": k,
                    "wallets": len(wallets),
                    "k_pair": s.k_pair.get(den, 0),
                    "max_per_wallet": max(wallets.values(), default=0),
                }
            )
    return rows


def summary(rows: Sequence[CoinRow]) -> dict[str, Any]:
    bad = [r for r in rows if not r.ok]
    return {
        "coins": len(rows),
        "violations": len(bad),
        "max_ratio": max((r.worst / r.wasabi for r in rows), default=0.0),
        "reference_matches": sum(
            1 for r in rows if abs(r.reference - r.wasabi) <= r.wasabi * TOLERANCE
        ),
    }


def as_json(rows: Sequence[CoinRow], stats: Sequence[RoundStats]) -> dict[str, Any]:
    return {
        "summary": summary(rows),
        "coins": [{**asdict(r), "worst": r.worst, "ok": r.ok} for r in rows],
        "intersections": intersections(stats),
        "k_pair": k_pair_ratios(stats),
        "rounds": [
            {
                **asdict(s),
                "k": {str(a): n for a, n in s.k.items()},
                "k_pair": {str(a): n for a, n in s.k_pair.items()},
                "wallets_per_den": {
                    str(a): dict(c) for a, c in s.wallets_per_den.items()
                },
            }
            for s in stats
        ],
    }
