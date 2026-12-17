"""Class suggestions for unlabelled deposits.

Two heuristics, accepted:

- H1: another own output of the same deposit already has a founder, so
  this one most likely comes from the same place (a withdrawal to several
  own addresses, as in scenario E01).
- H2: the user's own label text (BIP-329, from another wallet) names one
  known provider, matched as a whole word, ignoring case and accents. Two
  providers in the texts of one coin give no suggestion.

A suggestion is never applied here: the user accepts it, one by one. A coin
that already has a founder gets none. Label texts come in already mapped to
the model's ids (the periphery reads BIP-329), so this module stays pure.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

from thegreycow.core.model.domain import FounderClass, TxType, Wallet
from thegreycow.core.presentation.explain import DEFAULT_LANG, message

PROVIDERS: Mapping[str, FounderClass] = {
    "Kraken": FounderClass.KYC,
    "Coinbase": FounderClass.KYC,
    "Binance": FounderClass.KYC,
    "Bitstamp": FounderClass.KYC,
    "Bitpanda": FounderClass.KYC,
    "Bit2Me": FounderClass.KYC,
    "Bisq": FounderClass.P2P_TRACE,
    "HodlHodl": FounderClass.P2P_TRACE,
    "RoboSats": FounderClass.P2P_TRACE,
    "Peach": FounderClass.P2P_TRACE,
}
"""Known providers and the class they suggest. Kept short; see the
Proposal before adding to it."""

_SPELLINGS: Mapping[str, tuple[str, ...]] = {"HodlHodl": ("hodl hodl",)}
"""Other ways of writing a provider, besides its name."""


@dataclass(frozen=True)
class Suggestion:
    """A suggested origin for an unlabelled deposit, by heuristic H1 (the same
    transaction as a labelled coin) or H2 (the text of its label)."""

    coin: str
    cls: FounderClass
    provider: str | None
    heuristic: str
    """``H1`` or ``H2``."""
    source: str
    """What it rests on: the labelled coin (H1) or the label text (H2)."""
    reason: str

    @property
    def tag(self) -> str:
        """As ``tgc label`` takes it: ``CLASS`` or ``CLASS:provider``."""
        return f"{self.cls.value}:{self.provider}" if self.provider else self.cls.value


def _fold(text: str) -> str:
    """Lowercase without accents, for matching names."""
    plain = unicodedata.normalize("NFKD", text)
    return "".join(c for c in plain if not unicodedata.combining(c)).lower()


def _pattern(name: str) -> re.Pattern[str]:
    spellings = (name, *_SPELLINGS.get(name, ()))
    words = "|".join(re.escape(_fold(s)) for s in spellings)
    return re.compile(rf"(?<![0-9a-z])(?:{words})(?![0-9a-z])")


_PATTERNS = {name: _pattern(name) for name in PROVIDERS}


def providers_in(text: str) -> list[str]:
    """Known providers named in ``text``, as whole words."""
    folded = _fold(text)
    return [name for name, pattern in _PATTERNS.items() if pattern.search(folded)]


def suggest(
    wallet: Wallet,
    texts: Mapping[str, str] | None = None,
    *,
    lang: str = DEFAULT_LANG,
) -> dict[str, list[Suggestion]]:
    """Suggestions for every own deposit output without a founder, by coin,
    in wallet order. ``texts``: the user's label text of a coin or of a
    transaction, by its id in the model, without TheGreyCow's own tags."""
    texts = texts or {}
    founders = wallet.founders
    result: dict[str, list[Suggestion]] = {}
    for tx in wallet.transactions:
        if tx.type is not TxType.RECEIVE:
            continue
        labelled = [o for o in tx.outputs if o.own and o.founder is not None]
        for out in tx.outputs:
            if not out.own or out.founder is not None:
                continue
            found: list[Suggestion] = []
            for other in labelled:
                assert other.founder is not None
                f = founders[other.founder]
                tag = f"{f.cls.value}:{f.provider}" if f.provider else f.cls.value
                found.append(
                    Suggestion(
                        out.id,
                        f.cls,
                        f.provider,
                        "H1",
                        other.id,
                        message(
                            "suggest_h1", lang, coin=out.id, other=other.id, tag=tag
                        ),
                    )
                )
                break  # one labelled sibling is enough
            found.extend(_by_name(out.id, tx.id, texts, lang))
            if found:
                result[out.id] = found
    return result


def _by_name(
    coin: str, tx_id: str, texts: Mapping[str, str], lang: str
) -> list[Suggestion]:
    """H2 over the transaction's label and the coin's. The transaction's comes
    first because it is the one the user writes: other wallets copy it to
    the output with additions of their own (Sparrow appends " (received)")."""
    named: dict[str, str] = {}
    for ref in (tx_id, coin):
        text = texts.get(ref, "").strip()
        for name in providers_in(text):
            named.setdefault(name, text)
    if len(named) != 1:
        return []
    ((name, text),) = named.items()
    cls = PROVIDERS[name]
    key = "suggest_h2_p2p" if cls is FounderClass.P2P_TRACE else "suggest_h2_kyc"
    return [
        Suggestion(
            coin,
            cls,
            name,
            "H2",
            text,
            message(key, lang, coin=coin, text=text, provider=name),
        )
    ]
