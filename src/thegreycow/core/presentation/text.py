"""Text of reports, genomes and proposals, line by line.

Shared by every client of the core (the CLI prints these lines, the desktop
interface shows them), so they say the same. Pure: only the message catalog
of ``thegreycow.core.presentation.explain``.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import Enum
from typing import Any

from thegreycow.core.model.domain import (
    Founder,
    Wallet,
    is_payee_founder,
    is_revelation_founder,
)
from thegreycow.core.model.genome import Genome
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.presentation.explain import (
    GROUP_NAMES,
    SHORT_ID,
    VERDICT_NAMES,
    coins_text,
    fmt_anonset,
    fmt_number,
    founder_name,
    message,
    profile_label,
    rounds_text,
)
from thegreycow.core.privacy.anonset import Observer
from thegreycow.core.privacy.evaluate import Report
from thegreycow.core.privacy.exclusions import ExclusionAdvice, outpoint
from thegreycow.core.privacy.params import BUILTIN_PROFILES, Profile, profile_changes
from thegreycow.core.privacy.pockets import Pocket, Pockets
from thegreycow.core.privacy.suggest import Suggestion
from thegreycow.core.select import Proposal
from thegreycow.core.select.maxspend import MaxResult, MaxSpend


def verdict_name(report: Report, lang: str) -> str:
    """The name of the report's verdict in ``lang``."""
    return VERDICT_NAMES[report.verdict.name][lang]


def report_lines(report: Report, lang: str, *, show_cost: bool = True) -> list[str]:
    """Verdict, cost (spends only) and one line per explanation."""
    lines = [message("cli_verdict", lang, verdict=verdict_name(report, lang))]
    if show_cost:
        per = report.bits_per_observer
        leak = per.get(str(Observer.LEAK))
        lines.append(
            message(
                "cli_cost" if leak is None else "cli_cost_leak",
                lang,
                bits=fmt_number(report.bits, lang, 2),
                sats=fmt_number(report.sats, lang),
                chain=fmt_number(per.get(str(Observer.CHAIN), 0.0), lang, 2),
                recipient=fmt_number(per.get(str(Observer.RECIPIENT), 0.0), lang, 2),
                leak=fmt_number(leak or 0.0, lang, 2),
            )
        )
    lines.extend(f"- {line}" for line in report.explanations)
    return lines


def genome_lines(gen: Genome, wallet: Wallet, profile: Profile, lang: str) -> list[str]:
    """The lines of a genome, as ``tgc genome`` prints them."""
    lines = [message("cli_coin", lang, coin=gen.coin)]
    if gen.founders:
        names = sorted(
            f"{founder_name(wallet.founder(f), lang)} ({wallet.founder(f).cls.value})"
            for f in gen.founders
            if not is_revelation_founder(f)
        )
        lines.append(message("cli_founders", lang, names=", ".join(names)))
    if gen.group is None:
        lines.append(message("cli_no_founders", lang))
    else:
        lines.append(message("cli_group", lang, group=GROUP_NAMES[gen.group][lang]))
    leak = gen.anonset.get(str(Observer.LEAK))
    lines.append(
        message(
            "cli_anonset" if leak is None else "cli_anonset_leak",
            lang,
            chain=fmt_anonset(gen.anonset[str(Observer.CHAIN)], lang),
            recipient=fmt_anonset(gen.anonset[str(Observer.RECIPIENT)], lang),
            leak=fmt_anonset(leak or 1.0, lang),
        )
    )
    revealed = sorted(
        str(wallet.founder(f).provider)
        for f in gen.founders
        if is_revelation_founder(f)
    )
    if revealed:
        lines.append(message("cli_revealed", lang, names=", ".join(revealed)))
    lines.append(message("cli_hops", lang, hops=gen.blind_hops))
    if gen.toxic:
        lines.append(message("cli_toxic", lang))
    if gen.rounds_left:
        lines.append(
            message("cli_left", lang, rounds=rounds_text(gen.rounds_left, lang))
        )
    elif gen.rounds_left == 0:
        lines.append(message("cli_mature", lang, profile=profile_name(profile, lang)))
    lines.extend(gen.explanations)
    return lines


def proposal_lines(n: int, p: Proposal, lang: str) -> list[str]:
    """The lines of proposal ``n`` of ``tgc send``: coins, the cost broken down, verdict
    and explanations."""
    lines = [
        message("cli_proposal", lang, n=n, coins=", ".join(p.coins)),
        message(
            "cli_proposal_cost",
            lang,
            total=fmt_number(p.total, lang),
            privacy=fmt_number(p.privacy_sats, lang),
            bits=fmt_number(p.report.bits, lang, 2),
            fee=fmt_number(p.fees.fee, lang),
            change=fmt_number(p.fees.change, lang),
            change_cost=fmt_number(p.fees.change_cost, lang),
            verdict=verdict_name(p.report, lang),
        ),
    ]
    if p.unconfirmed:
        lines.append(
            message("cli_proposal_unconfirmed", lang, coins=", ".join(p.unconfirmed))
        )
    lines.extend(f"  - {line}" for line in p.report.explanations)
    return lines


def left_out_line(coins: Sequence[str], lang: str) -> str:
    """The coins the user asked the selector not to use."""
    return message("cli_left_out", lang, coins=", ".join(coins))


def waiting_lines(coins: Sequence[str], could_pay: int | None, lang: str) -> list[str]:
    """The coins the policy leaves out until they confirm, apart from the
    user's choice, and whether they would have paid."""
    lines = []
    if coins:
        lines.append(message("cli_waiting", lang, coins=", ".join(coins)))
    if could_pay is not None:
        lines.append(
            message("cli_waiting_could_pay", lang, sats=fmt_number(could_pay, lang))
        )
    return lines


def eval_waiting_line(wallet: Wallet, coins: Sequence[str], lang: str) -> str | None:
    """The bench note on coins the Selector does not use until they confirm."""
    waiting = set(wallet.waiting_confirmation())
    found = [c for c in coins if c in waiting]
    if not found:
        return None
    return message("cli_eval_waiting", lang, coins=", ".join(found))


def max_lines(result: MaxSpend, profile: Profile, lang: str) -> list[str]:
    """The wallet's total and spendable sums, then the three answers of
    ``max_spend``, each with its warnings. An answer equal to the previous
    one is not repeated."""
    lines = [
        message(
            "cli_max_totals",
            lang,
            total=fmt_number(result.total, lang),
            spendable=fmt_number(result.spendable, lang),
        )
    ]
    if result.left_out:
        lines.append(left_out_line(result.left_out, lang))
    lines += waiting_lines(result.waiting, None, lang)
    if result.no_block is None:
        return [
            *lines,
            message("cli_max_none", lang, profile=profile_name(profile, lang)),
        ]
    lines += _max_result("cli_max_no_block", result.no_block, lang)
    previous = result.no_block
    for key, answer in (
        ("cli_max_no_serious", result.no_serious),
        ("cli_max_no_warning", result.no_warning),
    ):
        if answer is None:
            lines.append(
                message(f"{key}_none", lang, profile=profile_name(profile, lang))
            )
            break
        if answer.coins != previous.coins:
            lines += _max_result(key, answer, lang)
        previous = answer
    return lines


def _max_result(key: str, r: MaxResult, lang: str) -> list[str]:
    lines = [
        message(
            key,
            lang,
            amount=fmt_number(r.amount, lang),
            coins=", ".join(r.coins),
            fee=fmt_number(r.fee, lang),
            verdict=verdict_name(r.report, lang),
        )
    ]
    if r.unconfirmed:
        lines.append(
            message("cli_max_unconfirmed", lang, coins=", ".join(r.unconfirmed))
        )
    lines.extend(f"  - {line}" for line in r.report.explanations)
    return lines


def pocket_lines(result: Pockets, lang: str) -> list[str]:
    """Every pocket with its verdict and internal cost first, then its most
    in one transaction; then the coins that are apart, with their reason."""
    lines: list[str] = []
    if not result.pockets:
        lines.append(message("cli_pockets_none", lang))
    for n, pocket in enumerate(result.pockets, start=1):
        lines += pocket_detail(n, pocket, lang)
    for coin in result.apart:
        lines.append(
            apart_line(coin.coin, coin.rules, coin.rounds_left, lang, coin.waiting)
        )
    return lines


def pocket_title(n: int, pocket: Pocket, lang: str) -> str:
    groups = ", ".join(GROUP_NAMES[g][lang] for g in pocket.groups)
    return message(
        "cli_pocket",
        lang,
        n=n,
        group=groups or "?",
        total=fmt_number(pocket.total, lang),
        count=coins_text(len(pocket.coins), lang),
        verdict=verdict_name(pocket.report, lang),
        bits=fmt_number(pocket.bits, lang, 2),
    )


def pocket_detail(n: int, pocket: Pocket, lang: str) -> list[str]:
    """The lines of pocket ``n``: its title, coins, maximum and explanations."""
    lines = [
        pocket_title(n, pocket, lang),
        message("cli_pocket_coins", lang, coins=", ".join(pocket.coins)),
    ]
    if pocket.max is None:
        lines.append(message("cli_pocket_max_none", lang))
    else:
        lines.append(
            message(
                "cli_pocket_max",
                lang,
                amount=fmt_number(pocket.max.amount, lang),
                count=coins_text(len(pocket.max.coins), lang),
                coins=", ".join(pocket.max.coins),
            )
        )
    lines.extend(f"  - {line}" for line in pocket.report.explanations)
    return lines


def apart_line(
    coin: str,
    rules: frozenset[str],
    rounds_left: int | None,
    lang: str,
    waiting: bool = False,
) -> str:
    """The line of a coin that cannot be spent even alone: its rules and the rounds it
    needs, or that it waits for a confirmation."""
    if waiting:
        return message("cli_pocket_apart_waiting", lang, coin=coin)
    names = ", ".join(sorted(rules))
    if rounds_left:
        return message(
            "cli_pocket_apart_left",
            lang,
            coin=coin,
            rules=names,
            rounds=rounds_text(rounds_left, lang),
        )
    return message("cli_pocket_apart", lang, coin=coin, rules=names)


def exclusion_lines(advice: ExclusionAdvice, wallet: Wallet, lang: str) -> list[str]:
    """The round's group, the coins to exclude (required, then advised) with
    their outpoint, amount, label and reason, and what can go in."""
    outputs = wallet.outputs()
    if advice.group is None:
        lines = [message("cli_excl_none_group", lang)]
    else:
        key = "cli_excl_group_chosen" if advice.chosen else "cli_excl_group"
        lines = [message(key, lang, group=GROUP_NAMES[advice.group][lang])]
    if not advice.excluded:
        lines.append(message("cli_excl_nothing", lang))
    for title, items in (
        ("cli_excl_hard", advice.hard),
        ("cli_excl_soft", advice.soft),
    ):
        if not items:
            continue
        lines.append(message(title, lang))
        for e in items:
            txid, n = outpoint(wallet, e.coin)
            out = outputs[e.coin][1]
            lines.append(
                message(
                    "cli_excl_item",
                    lang,
                    outpoint=f"{txid}:{n}",
                    amount=fmt_number(out.amount, lang),
                    label=coin_label(wallet, e.coin),
                    rule=e.rule if e.hard else "-",
                    reason=e.reason,
                )
            )
    if advice.keep_soft:
        lines.append(message("cli_excl_keep", lang, coins=", ".join(advice.keep_soft)))
    else:
        lines.append(message("cli_excl_keep_none", lang))
    return lines


def coin_label(wallet: Wallet, coin: str) -> str:
    """The founders of a coin by name, or its own founder: what the user
    called it when labelling. An origin without a name keeps a short id
    (a scenario's ``f1``) and shows its class (``F2F-anon``) instead of a
    long one: in a data directory that is the deposit's txid."""
    out = wallet.outputs()[coin][1]
    if out.founder is not None and out.founder in wallet.founders:
        return _column_name(wallet.founder(out.founder))
    names = sorted(
        {_column_name(wallet.founder(f)) for f in AncestryGraph(wallet).founders(coin)}
    )
    return ", ".join(names) or "?"


def _column_name(founder: Founder) -> str:
    named = founder.provider or founder.method or is_revelation_founder(founder.id)
    if named or is_payee_founder(founder.id) or len(founder.id) <= SHORT_ID:
        return founder_name(founder)
    return founder.cls.value


def suggestion_lines(coin: str, found: Sequence[Suggestion], lang: str) -> list[str]:
    """The numbered suggestions of one coin, as ``tgc label`` lists them."""
    lines = [message("cli_suggestions_for", lang, coin=coin)]
    for n, sg in enumerate(found, start=1):
        lines.append(
            message(
                "cli_suggestion",
                lang,
                n=n,
                tag=sg.tag,
                heuristic=sg.heuristic,
                reason=sg.reason,
            )
        )
    return lines


def profile_name(prof: Profile, lang: str) -> str:
    """Name of the built-in profile ``prof`` starts from, as shown."""
    return profile_label(prof.base, lang)


def profile_lines(prof: Profile, lang: str) -> list[str]:
    """The active profile: its base and each change, with the built-in value."""
    name = profile_name(prof, lang)
    diff = profile_changes(prof)
    mix = message(
        "cli_profile_mix",
        lang,
        identified=message(f"cli_mix_{prof.mix_identified.value}", lang),
        trail=message(f"cli_mix_{prof.mix_trail.value}", lang),
        untraced=message(f"cli_mix_{prof.mix_untraced.value}", lang),
        cross=message(f"cli_mix_{prof.mix_trail_untraced.value}", lang),
        sisters=message(f"cli_sisters_{prof.sisters.value}", lang),
    )
    if not diff:
        return [message("cli_profile_active", lang, name=name), mix]
    base = BUILTIN_PROFILES[prof.base]
    return [message("cli_profile_changed", lang, name=name), mix] + [
        message(
            "cli_profile_change",
            lang,
            field=field,
            value=_shown(value),
            default=_shown(getattr(base, field)),
        )
        for field, value in diff.items()
    ]


def _shown(value: Any) -> str:
    return value.value if isinstance(value, Enum) else str(value)
