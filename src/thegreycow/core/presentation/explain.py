"""User-facing explanations, one sentence per finding (Spanish and English).

``describe`` turns a rule finding into a sentence; ``describe_cost`` explains
the biggest loss of the spend in terms of possible origins. Templates use
``str.format`` fields; numbers go through ``fmt_number`` so both languages
share the same rounding.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, assert_never

from thegreycow.core.model.domain import (
    Founder,
    FounderClass,
    Group,
    Wallet,
    is_payee_founder,
    is_revelation_founder,
)
from thegreycow.core.presentation.explain_messages import MESSAGES
from thegreycow.core.rules.findings import (
    Cooldown,
    CrossGroups,
    CrossGroupsByTable,
    CrossGroupsPermissive,
    CutRelated,
    CutSmall,
    CutTaken,
    CutWait,
    Finding,
    FirstLink,
    FreeLink,
    Immature,
    Intersection,
    PostMixChange,
    ReusedAddress,
    SameGroup,
    Sisters,
    UndoesMix,
    Unlabelled,
)

if TYPE_CHECKING:
    from thegreycow.core.model.graph import AncestryGraph
    from thegreycow.core.privacy.cost import PrivacyCost

DEFAULT_LANG = "es"
LANGS = ("es", "en")

CANDIDATE_STATUS: dict[str, dict[str, str]] = {
    "pending": {"es": "pendiente", "en": "pending"},
    "confirmed": {"es": "coinjoin confirmado", "en": "confirmed coinjoin"},
    "rejected": {"es": "no es un coinjoin", "en": "not a coinjoin"},
}

VERDICT_NAMES: dict[str, dict[str, str]] = {
    "PERMIT": {"es": "Permitir", "en": "Permit"},
    "INFO": {"es": "Informativo", "en": "Info"},
    "WARNING": {"es": "Aviso", "en": "Warning"},
    "STRONG_WARNING": {"es": "Aviso fuerte", "en": "Strong warning"},
    "RECOMMENDATION": {"es": "Recomendación", "en": "Recommendation"},
    "BLOCK": {"es": "Bloqueo", "en": "Block"},
}

GROUP_NAMES: dict[Group, dict[str, str]] = {
    Group.IDENTIFIED: {"es": "identificado", "en": "identified"},
    Group.FINANCIAL_TRAIL: {"es": "rastro financiero", "en": "financial trail"},
    Group.UNTRACED: {"es": "sin rastro", "en": "untraced"},
}

AND = {"es": "y", "en": "and"}


def message(key: str, lang: str = DEFAULT_LANG, **fields: Any) -> str:
    """The template ``key`` in ``lang``, filled with ``fields``."""
    return MESSAGES[key][lang].format(**fields)


def fmt_number(value: float, lang: str = DEFAULT_LANG, decimals: int = 0) -> str:
    """Thousands and decimal separators by language (es: 3.900 / 7,8)."""
    text = f"{value:,.{decimals}f}"
    if lang == "es":
        text = text.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return text


def fmt_anonset(value: float, lang: str = DEFAULT_LANG) -> str:
    """Anonsets as whole possible origins, like the scenarios ("de 35 a 7").

    Halves round up (50,5 -> 51), not to even as ``round`` does.
    """
    return fmt_number(math.floor(value + 0.5), lang)


def coins_text(n: int, lang: str = DEFAULT_LANG) -> str:
    return message("coins_one", lang) if n == 1 else message("coins_many", lang, n=n)


def blocks_text(n: int, lang: str = DEFAULT_LANG) -> str:
    if n == 1:
        return message("blocks_one", lang)
    return message("blocks_many", lang, n=fmt_number(n, lang))


def rounds_text(n: int, lang: str = DEFAULT_LANG) -> str:
    """ "1 round" or "n rounds", in ``lang``."""
    return message("rounds_one", lang) if n == 1 else message("rounds_many", lang, n=n)


def join(items: Sequence[str], lang: str = DEFAULT_LANG) -> str:
    items = list(items)
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} {AND[lang]} {items[-1]}"


SHORT_ID = 12
"""Ids up to this length are shown whole (scenario ids are short)."""


def profile_label(base: str, lang: str = DEFAULT_LANG) -> str:
    """Shown name of the built-in profile ``base`` ("Ahorro", not "economy")."""
    return message(f"profile_name_{base}", lang)


def _r0(d: Unlabelled, lang: str, key: str) -> str:
    """R0, or its payee form when only undeclared payments are missing."""
    roots = d.roots
    if roots and all(is_payee_founder(r) for r in roots):
        txids = ", ".join(sorted(r.rpartition(":")[0] for r in roots))
        return message(f"{key}_payee", lang, coin=d.coin, txids=txids)
    return message(key, lang, coin=d.coin)


def founder_name(founder: Founder, lang: str | None = None) -> str:
    """What the user called an origin: its provider or method.

    Without either, a scenario id ("f1") is shown as it is. A synced
    wallet's id is the deposit txid, shortened to "6e708464…"; with
    ``lang`` (in a sentence) it reads "an unnamed deposit (6e708464…)".
    """
    if founder.cls is FounderClass.REV:
        return message(
            "founder_revelation", lang or DEFAULT_LANG, name=founder.provider
        )
    name = founder.provider or founder.method
    if name:
        return name
    if is_payee_founder(founder.id):
        tx_id = founder.id.rpartition(":")[0]
        short_tx = tx_id if len(tx_id) <= SHORT_ID else f"{tx_id[:8]}…"
        return message("founder_payee", lang or DEFAULT_LANG, id=short_tx)
    if len(founder.id) <= SHORT_ID:
        return founder.id
    short = f"{founder.id[:8]}…"
    if lang is None:
        return short
    return message("founder_unnamed", lang, id=short)


def pair_names(pairs: Sequence[tuple[str, str]], wallet: Wallet, lang: str) -> str:
    """The founders that a spend links, by name.

    One pair reads "Kraken and Bitstamp" or "Kraken (two distinct deposits)".
    More pairs list the origins once each instead of every
    pair: "3 origins: Kraken (two distinct deposits) and Bitstamp".
    """
    founders: list[str] = []
    for pair in pairs:
        for f in pair:
            if f not in founders:
                founders.append(f)
    counts: dict[str, int] = {}
    for f in founders:
        name = founder_name(wallet.founder(f), lang)
        counts[name] = counts.get(name, 0) + 1
    names = [_origin_name(name, n, lang) for name, n in counts.items()]
    if len(pairs) == 1:
        return join(names, lang)
    return message("R5_origins", lang, n=len(founders), names=join(names, lang))


def _origin_name(name: str, n: int, lang: str) -> str:
    if n == 1:
        return name
    if n == 2:
        return message("R5_same", lang, name=name)
    return message("R5_same_many", lang, name=name, n=n)


def tied_coins(coins: Sequence[tuple[str, int]], lang: str) -> dict[str, str]:
    """The untraced coins a free cross pair ties to the bank trail."""
    items = [
        message("R5_coin", lang, coin=c, amount=fmt_number(a, lang)) for c, a in coins
    ]
    tied = "R5_tied_one" if len(items) == 1 else "R5_tied_many"
    return {"coins": join(items, lang), "tied": message(tied, lang)}


def describe(
    finding: Finding,
    wallet: Wallet,
    lang: str = DEFAULT_LANG,
    *,
    with_r8: bool = False,
) -> str:
    """One sentence for a spend finding.

    ``with_r8`` says that an R8 line follows: R4 then leaves out the advice
    to spend the coins in separate payments, so it is not said twice.
    """
    match finding.data:
        case Unlabelled() as d:
            return _r0(d, lang, "R0")
        case SameGroup() | CrossGroups() as d:
            return _r1(d, wallet, lang, "R1")
        case CrossGroupsByTable(groups=groups):
            return message("R1_table", lang, groups=_groups_text(groups, lang))
        case CrossGroupsPermissive(groups=groups, anonset=anonset):
            return message(
                "R1_permissive",
                lang,
                groups=_groups_text(groups, lang),
                anonset=fmt_anonset(anonset, lang),
            )
        case UndoesMix() as d:
            key = "R2_change" if d.toxic_change else "R2_cluster"
            return message(key, lang, linked=d.linked, mixed=d.mixed, k=d.k)
        case Immature() as d:
            left = ""
            if d.rounds_left == 1:
                left = message("R3_left_one", lang)
            elif d.rounds_left:
                left = message("R3_left", lang, rounds=d.rounds_left)
            # Only what falls short: the anonset, the rounds or both.
            short_a = d.anonset < d.a_min
            short_h = d.hops < d.min_hops
            key = "R3" if short_a == short_h else "R3_anonset" if short_a else "R3_hops"
            return message(
                key,
                lang,
                coin=d.coin,
                anonset=fmt_number(d.anonset, lang, 1),
                a_min=fmt_number(d.a_min, lang),
                hops=rounds_text(d.hops, lang),
                min_hops=d.min_hops,
                left=left,
            )
        case Sisters(coins=coins, via=via):
            key = "R4_with_R8" if with_r8 else "R4"
            text = message(key, lang, coins=join(coins, lang))
            if via:
                rets, sents = zip(*via, strict=True)
                key = "R4_via" if len(via) == 1 else "R4_via_many"
                text += message(
                    key, lang, coin=join(rets, lang), sent=join(sents, lang)
                )
            return text
        case FirstLink(pairs=pairs):
            return message("R5", lang, pairs=pair_names(pairs, wallet, lang))
        case FreeLink() as d:
            linked = pair_names(d.pairs, wallet, lang)
            if d.cross:
                tied = tied_coins(d.tied or (), lang)
                return message("R5_free_cross", lang, pairs=linked, **tied)
            return message("R5_free", lang, pairs=linked)
        case ReusedAddress(address=address):
            return message("R6", lang, address=address)
        case PostMixChange() as d:
            key = "R7_merge" if d.merged else "R7_alone"
            if d.change is not None:
                key += "_cut"
            return message(key, lang, coin=d.coin, change=d.change)
        case Intersection() as d:
            names = sorted({founder_name(wallet.founder(f), lang) for f in d.founders})
            origin = (
                message("R8_origin", lang, name=names[0]) if len(names) == 1 else ""
            )
            return message(
                "R8",
                lang,
                coins=join(list(d.pair), lang),
                origin=origin,
                rounds=len(d.rounds),
            )
        case Cooldown() as d:
            return message(
                "R9",
                lang,
                coin=d.coin,
                elapsed=blocks_text(d.elapsed, lang),
                cooldown=blocks_text(d.cooldown, lang),
            )
        case CutTaken() | CutWait() | CutSmall() | CutRelated():
            raise KeyError(f"no spend explanation for {finding.rule}")
        case _:
            assert_never(finding.data)


def describe_coinjoin(
    finding: Finding, wallet: Wallet, lang: str = DEFAULT_LANG
) -> str:
    """One sentence for a coinjoin exclusion (only R0, R1 and R2 apply)."""
    match finding.data:
        case Unlabelled() as d:
            return _r0(d, lang, "cj_R0")
        case SameGroup() as d:
            return _r1(d, wallet, lang, "cj_R1")
        case (
            CrossGroups(groups=groups)
            | CrossGroupsByTable(groups=groups)
            | CrossGroupsPermissive(groups=groups)
        ):
            return message("cj_R1", lang, groups=_groups_text(groups, lang))
        case UndoesMix() as d:
            return message("cj_R2", lang, mixed=d.mixed, linked=d.linked)
        case (
            Immature()
            | Sisters()
            | FirstLink()
            | FreeLink()
            | ReusedAddress()
            | PostMixChange()
            | Intersection()
            | Cooldown()
            | CutTaken()
            | CutWait()
            | CutSmall()
            | CutRelated()
        ):
            raise KeyError(f"no coinjoin explanation for {finding.rule}")
        case _:
            assert_never(finding.data)


def describe_cut(finding: Finding, wallet: Wallet, lang: str = DEFAULT_LANG) -> str:
    """One sentence for a finding of ``evaluate_cut``."""
    match finding.data:
        case Unlabelled() as d:
            return _r0(d, lang, "cut_R0")
        case SameGroup() as d:
            return _r1(d, wallet, lang, "cut_R1")
        case (
            CrossGroups(groups=groups)
            | CrossGroupsByTable(groups=groups)
            | CrossGroupsPermissive(groups=groups)
        ):
            return message("cut_R1", lang, groups=_groups_text(groups, lang))
        case CutRelated(pairs=pairs):
            texts = [join(pair, lang) for pair in pairs]
            return message("cut_related", lang, pairs=join(texts, lang))
        case CutWait(coin=coin):
            return message("cut_wait", lang, coin=coin)
        case CutSmall() as d:
            return message(
                "cut_small",
                lang,
                coin=d.coin,
                amount=fmt_number(d.amount, lang),
                min=fmt_number(d.minimum, lang),
            )
        case CutTaken(coin=coin, cut=cut):
            return message("cut_taken", lang, coin=coin, cut=cut)
        case (
            UndoesMix()
            | Immature()
            | Sisters()
            | FirstLink()
            | FreeLink()
            | ReusedAddress()
            | PostMixChange()
            | Intersection()
            | Cooldown()
        ):
            raise KeyError(f"no cut explanation for {finding.rule}")
        case _:
            assert_never(finding.data)


def _groups_text(groups: Mapping[int, object], lang: str) -> str:
    return join([GROUP_NAMES[Group(g)][lang] for g in sorted(groups)], lang)


def _r1(d: SameGroup | CrossGroups, wallet: Wallet, lang: str, key: str) -> str:
    """R1 with its plain sentence (``key``) or, for founders of one group
    that the mixing table keeps apart, ``key + "_same_group"``. Shared by
    spends, coinjoins and cuts."""
    if isinstance(d, SameGroup):
        return message(
            f"{key}_same_group",
            lang,
            group=GROUP_NAMES[Group(d.group)][lang],
            pairs=pair_names(d.pairs, wallet, lang),
        )
    return message(key, lang, groups=_groups_text(d.groups, lang))


def describe_leak(
    graph: AncestryGraph,
    coins: Sequence[str],
    cost: PrivacyCost,
    lang: str = DEFAULT_LANG,
) -> str | None:
    """Why the leak is the worst observer: part of the coins is revealed and
    the spend ties the rest to it."""
    if str(cost.worst.observer) != "leak" or cost.bits <= 0:
        return None
    names = sorted(
        {
            str(graph.wallet.founder(f).provider)
            for c in coins
            for f in graph.founders(c)
            if is_revelation_founder(f)
        }
    )
    if not names:
        return None
    return message("explain_leak", lang, names=", ".join(names))


def describe_cost(
    cost: PrivacyCost, wallet: Wallet, lang: str = DEFAULT_LANG
) -> str | None:
    """The biggest founder loss of the worst observer, if it is at least 1 bit."""
    losses = [x for x in cost.worst.losses if x.bits >= 1]
    if not losses:
        return None
    loss = max(losses, key=lambda x: x.bits)
    before = fmt_anonset(loss.anonset_before, lang)
    if math.floor(loss.anonset_after + 0.5) <= 1:
        name = founder_name(wallet.founder(loss.founder), lang)
        return message("cost_cancel", lang, name=name, before=before)
    return message(
        "cost_reduce", lang, before=before, after=fmt_anonset(loss.anonset_after, lang)
    )
