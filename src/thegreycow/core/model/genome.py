"""Derived view of a single UTXO (design v2, "Genoma"). Never stored."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from thegreycow.core.model.domain import Group, Wallet
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.presentation.explain import (
    DEFAULT_LANG,
    fmt_anonset,
    fmt_number,
    message,
    profile_label,
    rounds_text,
)
from thegreycow.core.privacy.anonset import AnonsetEngine, Observer, engine_for
from thegreycow.core.privacy.params import Profile, group_of


@dataclass(frozen=True)
class Genome:
    """What the model knows of one coin: founders and group, anonsets, blind hops,
    whether it is toxic, and what it still needs to mature."""

    coin: str
    founders: frozenset[str]
    group: Group | None
    """Most identified group in the ancestry; None while a root is unlabelled."""
    anonset: Mapping[str, float]
    """Effective anonset per observer (``chain``, ``recipient``)."""
    wasabi_anonset: float
    """Reference anonset as Wasabi's BlockchainAnalyzer computes it."""
    blind_hops: int
    toxic: bool
    diversity: float
    """Simpson index over founder attributions, 1 - sum(p^2), chain observer."""
    rounds_left: int | None = None
    """Rounds still needed to reach A_min and the minimum blind hops."""
    remix_cost: int | None = None
    remix_cost_warning: bool = False
    explanations: tuple[str, ...] = field(default_factory=tuple)


def genome(
    wallet: Wallet,
    coin: str,
    profile: Profile,
    *,
    engine: AnonsetEngine | None = None,
    lang: str = DEFAULT_LANG,
) -> Genome:
    """The genome of ``coin`` under ``profile``. ``engine`` reuses an anonset engine of
    the same wallet and profile."""
    engine = engine_for(wallet, profile, engine)
    g = engine.graph
    founders = g.founders(coin)
    group: Group | None = None
    if not g.unlabelled_roots(coin) and founders:
        overrides = wallet.settings.group_overrides
        group = max(group_of(wallet.founder(f).cls, overrides) for f in founders)

    anonsets = engine.anonsets(coin)
    p = 1 / anonsets[Observer.CHAIN]
    diversity = 1 - len(founders) * p * p if founders else 0.0

    maturity = engine.maturity(coin)
    explanations: list[str] = []
    explanations += payjoin_explanations(wallet, coin, engine, lang)
    if maturity.remix_cost_warning:
        assert maturity.remix_cost is not None and maturity.rounds_left is not None
        amount = g.output(coin).amount
        explanations.append(
            message(
                "remix_cost_warning",
                lang,
                rounds=rounds_text(maturity.rounds_left, lang),
                profile=profile_label(profile.base, lang),
                cost=fmt_number(maturity.remix_cost, lang),
                pct=fmt_number(100 * maturity.remix_cost / amount, lang, 1),
            )
        )

    return Genome(
        coin=coin,
        founders=founders,
        group=group,
        anonset={str(o): a for o, a in anonsets.items()},
        wasabi_anonset=engine.wasabi_anonset(coin),
        blind_hops=g.blind_hops(coin),
        toxic=g.is_toxic(coin),
        diversity=diversity,
        rounds_left=maturity.rounds_left,
        remix_cost=maturity.remix_cost,
        remix_cost_warning=maturity.remix_cost_warning,
        explanations=tuple(explanations),
    )


def payjoin_merge(
    wallet: Wallet, txid: str, graph: AncestryGraph | None = None
) -> tuple[Group, Group] | None:
    """``(own, incoming)`` groups when the received payjoin ``txid`` joined
    labelled own coins with a labelled payment of another group (the
    receiving wallet chose it, so it is reported, not blocked)."""
    tx = wallet.tx(txid)
    if tx.incoming is None or tx.incoming.founder is None:
        return None
    g = AncestryGraph(wallet) if graph is None else graph
    overrides = wallet.settings.group_overrides
    founders: set[str] = set()
    for x in tx.inputs:
        if g.unlabelled_roots(x):
            return None
        founders |= g.founders(x)
    if not founders:
        return None
    own = max(group_of(wallet.founder(f).cls, overrides) for f in founders)
    incoming = group_of(wallet.founder(tx.incoming.founder).cls, overrides)
    return (own, incoming) if incoming != own else None


def payjoin_explanations(
    wallet: Wallet, coin: str, engine: AnonsetEngine, lang: str
) -> list[str]:
    """What a received payjoin did to an output of it: the mixing of the coin
    we added stops counting, and the payment may raise the group."""
    g = engine.graph
    tx = g.created_by(coin)
    if tx.incoming is None:
        return []
    found = []
    before = min(engine.anonset(x) for x in tx.inputs)
    if before > 1:
        found.append(
            message("payjoin_undid_mix", lang, before=fmt_anonset(before, lang))
        )
    merged = payjoin_merge(wallet, tx.id, g)
    if merged is not None:
        own, incoming = merged
        found.append(
            message(
                "payjoin_merged_groups",
                lang,
                txid=tx.id,
                own=int(own),
                incoming=int(incoming),
                result=int(max(own, incoming)),
            )
        )
    return found
