"""``tgc eval``, ``genome``, ``max``, ``pockets``, ``exclusions``, ``send`` and
``profile``: what can be spent and how."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction
from pathlib import Path
from typing import Any, TextIO

import yaml

from thegreycow import datadir
from thegreycow.cli.common import (
    EXIT_BLOCKED,
    EXIT_OK,
    PROFILE_HELP,
    CliError,
    _exclusions,
    _is_data_dir,
    _open,
    _password,
    _pending,
    _profile,
    _store,
)
from thegreycow.cli.output import (
    _cut_plan_json,
    _jsonable,
    _max_json,
    _print_genome,
    _print_json,
    _print_pending,
    _print_proposal,
    _print_report,
    _proposal_json,
    _report_json,
)
from thegreycow.core import (
    BUILTIN_PROFILES,
    DEFAULT_PROFILE,
    PREFERENCES,
    CutKind,
    CutPlan,
    Group,
    MaxSpend,
    Profile,
    Proposal,
    Selection,
    SpendRequest,
    Verdict,
    Wallet,
    adjust,
    eval_waiting_line,
    evaluate_coinjoin,
    evaluate_cut,
    evaluate_spend,
    exclusion_lines,
    exclusions,
    fmt_number,
    genome,
    left_out_line,
    matching_builtin,
    max_lines,
    max_spend,
    max_with_cut,
    message,
    needed_line,
    offered_max,
    offers_cut,
    outpoint,
    pending_ancestry,
    plan_cut,
    plan_lines,
    pocket_lines,
    pockets,
    profile_changes,
    profile_lines,
    profile_name,
    reset,
    select_coins,
    waiting_lines,
)
from thegreycow.examples import is_scenario_file
from thegreycow.files import write_private
from thegreycow.psbt import Built
from thegreycow.sync import ChainSource
from thegreycow.wallet_file import active_data
from thegreycow.wasabi_rpc import DEFAULT_PORT, curl_lines, exclude_payload


def add_eval(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc eval``."""
    ev = sub.add_parser("eval", parents=[common], help="evaluate spending coins")
    ev.add_argument("wallet", type=Path, help="data directory or wallet file")
    ev.add_argument("--coins", required=True, help="comma-separated coin ids")
    ev.add_argument("--profile", help=PROFILE_HELP)
    ev.add_argument("--to", dest="destination", help="destination address")
    ev.add_argument(
        "--height",
        type=int,
        help="current height (enables R9); default: the synced tip, if any",
    )
    ev.add_argument(
        "--coinjoin",
        action="store_true",
        help="evaluate registering the coins in the same round instead",
    )
    ev.set_defaults(handler=_cmd_eval)


def _cmd_eval(args: argparse.Namespace, out: TextIO) -> int:
    wf = _open(args.wallet, args)
    profile = _profile(wf, args.profile, args.lang)
    coins = [c.strip() for c in args.coins.split(",") if c.strip()]
    unspent = set(wf.wallet.unspent())
    for coin in coins:
        if coin not in unspent:
            raise CliError(message("cli_unknown_coin", args.lang, coin=coin))
    if args.coinjoin:
        report = evaluate_coinjoin(wf.wallet, coins, profile, lang=args.lang)
    else:
        report = evaluate_spend(
            wf.wallet,
            coins,
            profile,
            height=args.height if args.height is not None else wf.wallet.tip_height,
            destination=args.destination,
            lang=args.lang,
        )
    pending = pending_ancestry(wf.wallet, coins, _pending(args.wallet, args))
    waiting = eval_waiting_line(wf.wallet, coins, args.lang)
    if args.json:
        data = _report_json(report, coins, profile)
        data["pending_candidates"] = {t: list(c) for t, c in pending.items()}
        waiting_set = set(wf.wallet.waiting_confirmation())
        data["waiting"] = [c for c in coins if c in waiting_set]
        _print_json(data, out)
    else:
        _print_report(report, args.lang, out, show_cost=not args.coinjoin)
        if waiting is not None and not args.coinjoin:
            print(waiting, file=out)
        _print_pending(pending, args.wallet, args.lang, out)
    return EXIT_BLOCKED if report.verdict is Verdict.BLOCK else EXIT_OK


def add_genome(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc genome``."""
    gen = sub.add_parser("genome", parents=[common], help="show a coin's genome")
    gen.add_argument("wallet", type=Path)
    gen.add_argument("coin")
    gen.add_argument("--profile", help=PROFILE_HELP)
    gen.set_defaults(handler=_cmd_genome)


def _cmd_genome(args: argparse.Namespace, out: TextIO) -> int:
    wf = _open(args.wallet, args)
    profile = _profile(wf, args.profile, args.lang)
    if args.coin not in wf.wallet.outputs():
        raise CliError(message("cli_unknown_own_coin", args.lang, coin=args.coin))
    gen = genome(wf.wallet, args.coin, profile, lang=args.lang)
    if args.json:
        shown = _jsonable(gen)
        # The internal Wasabi reference stays out until it matches Wasabi.
        shown.pop("wasabi_anonset")
        _print_json({"profile": profile.name, **shown}, out)
    else:
        _print_genome(gen, wf, profile, args.lang, out)
    return EXIT_OK


def _send_cut_plan(
    wallet: Wallet,
    profile: Profile,
    args: argparse.Namespace,
    proposals: Sequence[Proposal],
    exclude: frozenset[str],
) -> CutPlan | None:
    """The roundtrip ``tgc send`` offers: when nothing can be sent without a block,
    or, if the setting says so, when every option has a strong warning."""
    verdicts = [p.report.verdict for p in proposals]
    if not offers_cut(wallet.settings, profile.base, verdicts):
        return None
    return plan_cut(wallet, profile, args.amount, args.feerate, exclude=exclude)


def _print_cut_offer(sent: _Sent, args: argparse.Namespace, out: TextIO) -> None:
    """The roundtrip offered, if any: why, and its plan."""
    plan, wallet, profile = sent.cut_offered, sent.wallet, sent.profile
    if plan is None:
        return
    amount, lang = args.amount, args.lang
    limit = max_spend(
        wallet,
        profile,
        args.feerate,
        args.destination,
        exclude=_exclusions(wallet, args.exclude, lang),
    )
    best = offered_max(limit, wallet, profile)
    why = needed_line(plan, wallet.settings, profile.base, amount, best, lang)
    report = evaluate_cut(wallet, plan.coins, profile, lang=lang)
    print(message("cli_send_cut_offer", lang), file=out)
    if why is not None:
        print(why, file=out)
    for line in plan_lines(plan, amount, report, lang):
        print(line, file=out)


def add_max(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc max``."""
    mx = sub.add_parser(
        "max", parents=[common], help="most that can be sent in one transaction"
    )
    mx.add_argument("wallet", type=Path, help="data directory or wallet file")
    mx.add_argument("--feerate", type=float, required=True, help="sat/vB")
    mx.add_argument("--profile", help=PROFILE_HELP)
    mx.add_argument("--to", dest="destination", help="destination address")
    mx.add_argument("--height", type=int, help="current height (enables R9)")
    mx.set_defaults(handler=_cmd_max)


def _cmd_max(args: argparse.Namespace, out: TextIO) -> int:
    wf = _open(args.wallet, args)
    profile = _profile(wf, args.profile, args.lang)
    result = max_spend(
        wf.wallet,
        profile,
        args.feerate,
        args.destination,
        height=args.height,
        lang=args.lang,
    )
    best = offered_max(result, wf.wallet, profile)
    cut_max = max_with_cut(wf.wallet, args.feerate)
    with_cut = cut_max if cut_max > best else None
    if args.json:
        _print_json(
            {
                "profile": profile.name,
                "no_block": _max_json(result.no_block),
                "no_serious": _max_json(result.no_serious),
                "no_warning": _max_json(result.no_warning),
                "total": result.total,
                "spendable": result.spendable,
                "excluded": {c: sorted(r) for c, r in result.excluded.items()},
                "waiting": list(result.waiting),
                "method": result.method,
                "with_cut": with_cut,
            },
            out,
        )
    else:
        for line in max_lines(result, profile, args.lang):
            print(line, file=out)
        if with_cut is not None:
            text = message(
                "cli_max_with_cut",
                args.lang,
                kind=CutKind.FEDIMINT.value,
                amount=fmt_number(with_cut, args.lang),
            )
            print(text, file=out)
    return EXIT_OK if result.no_block is not None else EXIT_BLOCKED


def add_pockets(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc pockets``."""
    po = sub.add_parser(
        "pockets", parents=[common], help="coins that can be spent together"
    )
    po.add_argument("wallet", type=Path, help="data directory or wallet file")
    po.add_argument(
        "--feerate", type=float, default=2.0, help="sat/vB, for each pocket's max"
    )
    po.add_argument("--profile", help=PROFILE_HELP)
    po.add_argument("--height", type=int, help="current height (enables R9)")
    po.set_defaults(handler=_cmd_pockets)


def _cmd_pockets(args: argparse.Namespace, out: TextIO) -> int:
    wf = _open(args.wallet, args)
    profile = _profile(wf, args.profile, args.lang)
    result = pockets(
        wf.wallet, profile, args.feerate, height=args.height, lang=args.lang
    )
    if args.json:
        _print_json(
            {
                "profile": profile.name,
                "method": result.method,
                "pockets": [
                    {
                        "coins": list(p.coins),
                        "total": p.total,
                        "bits": p.bits,
                        "groups": [str(g) for g in p.groups],
                        "verdict": p.report.verdict.name.lower(),
                        "rules": sorted(p.report.rules),
                        "max": _max_json(p.max),
                    }
                    for p in result.pockets
                ],
                "apart": [
                    {
                        "coin": a.coin,
                        "rules": sorted(a.rules),
                        "rounds_left": a.rounds_left,
                        "waiting": a.waiting,
                    }
                    for a in result.apart
                ],
            },
            out,
        )
    else:
        for line in pocket_lines(result, args.lang):
            print(line, file=out)
    return EXIT_OK


GROUP_ARGS = {
    "identified": Group.IDENTIFIED,
    "financial-trail": Group.FINANCIAL_TRAIL,
    "untraced": Group.UNTRACED,
}


def add_exclusions(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc exclusions``."""
    ex = sub.add_parser(
        "exclusions",
        parents=[common],
        help="coins to exclude from the next coinjoin round",
    )
    ex.add_argument("wallet", type=Path, help="data directory or wallet file")
    ex.add_argument("--profile", help=PROFILE_HELP)
    ex.add_argument(
        "--group",
        choices=["identified", "financial-trail", "untraced"],
        help="give the round to this group instead of the most sensitive one",
    )
    ex.add_argument("--rpc", action="store_true", help="also print Wasabi's RPC calls")
    ex.add_argument("--wasabi-wallet", help="Wasabi wallet name for the RPC calls")
    ex.add_argument(
        "--wasabi-port",
        type=int,
        help=f"Wasabi JSON-RPC port (default: the wallet's, else {DEFAULT_PORT})",
    )
    ex.set_defaults(handler=_cmd_exclusions)


def _cmd_exclusions(args: argparse.Namespace, out: TextIO) -> int:
    wf = _open(args.wallet, args)
    profile = _profile(wf, args.profile, args.lang)
    group = GROUP_ARGS[args.group] if args.group else None
    advice = exclusions(wf.wallet, profile, group=group, lang=args.lang)
    hard = [outpoint(wf.wallet, e.coin) for e in advice.hard]
    soft = [outpoint(wf.wallet, e.coin) for e in advice.soft]
    port = args.wasabi_port or wf.app.wasabi_port
    calls = curl_lines([*hard, *soft], args.wasabi_wallet, port)
    if args.json:
        _print_json(
            {
                "profile": profile.name,
                "group": None if advice.group is None else advice.group.name.lower(),
                "chosen": advice.chosen,
                "keep": list(advice.keep),
                "keep_soft": list(advice.keep_soft),
                "excluded": [
                    {
                        "coin": e.coin,
                        "txid": outpoint(wf.wallet, e.coin)[0],
                        "n": outpoint(wf.wallet, e.coin)[1],
                        "rule": e.rule,
                        "hard": e.hard,
                        "reason": e.reason,
                    }
                    for e in advice.excluded
                ],
                "rpc": [exclude_payload(txid, n) for txid, n in [*hard, *soft]],
            },
            out,
        )
        return EXIT_OK
    for line in exclusion_lines(advice, wf.wallet, args.lang):
        print(line, file=out)
    if args.rpc and calls:
        print(message("cli_excl_rpc", args.lang), file=out)
        for line in calls:
            print(f"  {line}", file=out)
    return EXIT_OK


@dataclass(frozen=True)
class _SentMax:
    """What ``send --max`` chose and built, for its two outputs."""

    result: MaxSpend
    profile: Profile
    built: Built | None
    psbt_text: str | None


def _cmd_send_max(args: argparse.Namespace, out: TextIO) -> int:
    """``send --max``: the most without a serious warning, all to one output."""
    sent = _send_max(args)
    if args.json:
        _send_max_json(sent, args, out)
        return EXIT_OK if sent.built else EXIT_BLOCKED
    return _send_max_text(sent, args, out)


def _send_max(args: argparse.Namespace) -> _SentMax:
    """Choose the maximum, build its PSBT and write it if ``--psbt``."""
    lang = args.lang
    with _store(args) as store:
        config = datadir.config_of(store)
        wf = store.load()
        profile = _profile(wf, args.profile, lang)
        exclude = _exclusions(wf.wallet, args.exclude, lang)
        result = max_spend(
            wf.wallet,
            profile,
            args.feerate,
            args.destination,
            lang=lang,
            exclude=exclude,
        )
        chosen = result.no_serious
        built = None
        if chosen is not None:
            if args.psbt is not None and args.psbt.exists() and not args.force:
                raise CliError(message("cli_exists", lang, path=args.psbt))
            source = ChainSource(store, config)
            built = datadir.build_psbt(
                store,
                source,
                chosen.coins,
                args.destination,
                chosen.amount,
                chosen.fees,
                chosen.report,
            )
    psbt_text = built.psbt.serialize() if built else None
    if built is not None and args.psbt is not None:
        datadir.write_psbt(built, args.psbt, binary=args.binary)
    return _SentMax(result, profile, built, psbt_text)


def _send_max_json(sent: _SentMax, args: argparse.Namespace, out: TextIO) -> None:
    built = sent.built
    _print_json(
        {
            "no_block": _max_json(sent.result.no_block),
            "no_serious": _max_json(sent.result.no_serious),
            "txid": built.txid if built else None,
            "psbt": sent.psbt_text if args.psbt is None else str(args.psbt),
        },
        out,
    )


def _send_max_text(sent: _SentMax, args: argparse.Namespace, out: TextIO) -> int:
    lang = args.lang
    chosen, built = sent.result.no_serious, sent.built
    for line in max_lines(sent.result, sent.profile, lang):
        print(line, file=out)
    if chosen is None or built is None:
        return EXIT_BLOCKED
    print(
        message("cli_max_sending", lang, amount=fmt_number(chosen.amount, lang)),
        file=out,
    )
    if args.psbt is None:
        print(sent.psbt_text, file=out)
    else:
        print(
            message("cli_psbt_written", lang, n=1, path=args.psbt, txid=built.txid),
            file=out,
        )
    return EXIT_OK


def add_send(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc send``."""
    se = sub.add_parser("send", parents=[common], help="choose coins, write a PSBT")
    se.add_argument("dir", type=Path)
    se.add_argument("--to", dest="destination", required=True)
    how_much = se.add_mutually_exclusive_group(required=True)
    how_much.add_argument("--amount", type=int, help="sats")
    how_much.add_argument(
        "--max",
        action="store_true",
        help="send the most possible without a serious warning (no change)",
    )
    se.add_argument("--feerate", type=float, required=True, help="sat/vB")
    se.add_argument("--profile", help=PROFILE_HELP)
    se.add_argument("--option", type=int, default=1, help="which option (1-3)")
    se.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="COIN",
        help="do not use this coin (repeatable)",
    )
    se.add_argument("--psbt", type=Path, help="write the PSBT here (base64)")
    se.add_argument("--binary", action="store_true", help="write a binary PSBT")
    se.add_argument("--force", action="store_true", help="overwrite the PSBT file")
    se.set_defaults(handler=_cmd_send)


@dataclass(frozen=True)
class _Sent:
    """What ``send --amount`` found and built, for its two outputs."""

    wallet: Wallet
    profile: Profile
    selection: Selection
    cut_offered: CutPlan | None
    pending: dict[str, tuple[str, ...]]
    chosen: Proposal | None
    built: Built | None
    psbt_text: str | None


def _cmd_send(args: argparse.Namespace, out: TextIO) -> int:
    if args.max:
        return _cmd_send_max(args, out)
    sent = _send(args)
    if args.json:
        _send_json(sent, args, out)
        return EXIT_OK if sent.selection.proposals else EXIT_BLOCKED
    return _send_text(sent, args, out)


def _send(args: argparse.Namespace) -> _Sent:
    """Run the Selector, build the chosen option's PSBT and write it if
    ``--psbt``."""
    lang = args.lang
    with _store(args) as store:
        config = datadir.config_of(store)
        wf = store.load()
        profile = _profile(wf, args.profile, lang)
        request = SpendRequest(
            amount=args.amount,
            feerate=args.feerate,
            destination=args.destination,
            height=wf.wallet.tip_height,
            change_types=datadir.change_types(store),
        )
        exclude = _exclusions(wf.wallet, args.exclude, lang)
        selection = select_coins(
            wf.wallet, profile, request, lang=lang, exclude=exclude
        )
        proposals = selection.proposals
        cut_offered = _send_cut_plan(wf.wallet, profile, args, proposals, exclude)
        shown = {c for p in proposals for c in p.coins} | set(selection.excluded)
        pending = pending_ancestry(wf.wallet, sorted(shown), datadir.pending(store))
        chosen: Proposal | None = None
        built = None
        if proposals:
            if not 1 <= args.option <= len(proposals):
                raise CliError(message("cli_bad_choice", lang, n=args.option))
            chosen = proposals[args.option - 1]
            if args.psbt is not None and args.psbt.exists() and not args.force:
                raise CliError(message("cli_exists", lang, path=args.psbt))
            source = ChainSource(store, config)
            built = datadir.build_psbt(
                store,
                source,
                chosen.coins,
                args.destination,
                args.amount,
                chosen.fees,
                chosen.report,
            )
    psbt_text = built.psbt.serialize() if built else None
    if built is not None and args.psbt is not None:
        datadir.write_psbt(built, args.psbt, binary=args.binary)
    return _Sent(
        wf.wallet, profile, selection, cut_offered, pending, chosen, built, psbt_text
    )


def _send_json(sent: _Sent, args: argparse.Namespace, out: TextIO) -> None:
    selection, built = sent.selection, sent.built
    _print_json(
        {
            "excluded": {c: sorted(r) for c, r in selection.excluded.items()},
            "rounds_left": selection.rounds_left,
            "left_out": list(selection.left_out),
            "waiting": list(selection.waiting),
            "waiting_could_pay": selection.waiting_could_pay,
            "method": selection.method,
            "proposals": [_proposal_json(p) for p in selection.proposals],
            "option": args.option if sent.chosen else None,
            "txid": built.txid if built else None,
            "psbt": sent.psbt_text if args.psbt is None else str(args.psbt),
            "pending_candidates": {t: list(c) for t, c in sent.pending.items()},
            "cut_plan": _cut_plan_json(sent.cut_offered),
        },
        out,
    )


def _send_text(sent: _Sent, args: argparse.Namespace, out: TextIO) -> int:
    lang = args.lang
    selection, built, profile = sent.selection, sent.built, sent.profile
    proposals = selection.proposals
    for coin, rules in sorted(selection.excluded.items()):
        names = ", ".join(sorted(rules))
        left = selection.rounds_left.get(coin)
        if left:
            text = message(
                "cli_excluded_left",
                lang,
                coin=coin,
                rules=names,
                rounds=left,
            )
        else:
            text = message("cli_excluded", lang, coin=coin, rules=names)
        print(text, file=out)
    if selection.left_out:
        print(left_out_line(selection.left_out, lang), file=out)
    for line in waiting_lines(selection.waiting, selection.waiting_could_pay, lang):
        print(line, file=out)
    _print_pending(sent.pending, args.dir, lang, out)
    if not proposals:
        print(
            message(
                "cli_no_proposal",
                lang,
                amount=fmt_number(args.amount, lang),
                profile=profile_name(profile, lang),
            ),
            file=out,
        )
        _print_cut_offer(sent, args, out)
        return EXIT_BLOCKED
    for n, prop in enumerate(proposals, start=1):
        _print_proposal(n, prop, lang, out)
    _print_cut_offer(sent, args, out)
    assert built is not None
    if args.psbt is None:
        print(sent.psbt_text, file=out)
    else:
        print(
            message(
                "cli_psbt_written",
                lang,
                n=args.option,
                path=args.psbt,
                txid=built.txid,
            ),
            file=out,
        )
    return EXIT_OK


def add_profile(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc profile``."""
    pr = sub.add_parser(
        "profile", parents=[common], help="show or change the active profile"
    )
    pr.add_argument("wallet", type=Path, help="data directory or wallet file")
    pr.add_argument(
        "--base", choices=list(BUILTIN_PROFILES), help="start from this profile"
    )
    pr.add_argument(
        "--reset", action="store_true", help="drop the changes over the base"
    )
    pr.add_argument(
        "--set",
        dest="changes",
        action="append",
        default=[],
        metavar="FIELD=VALUE",
        help="change one setting (repeat for more), e.g. a_min=10 or r1_max_p=1/1000",
    )
    pr.set_defaults(handler=_cmd_profile)


def _cmd_profile(args: argparse.Namespace, out: TextIO) -> int:
    lang = args.lang
    path: Path = args.wallet
    wf = _open(path, args)
    prof = wf.active
    if args.base:
        prof = replace(BUILTIN_PROFILES[args.base], name=args.base)
    if args.reset:
        prof = reset(prof)
    changes = dict(_parse_change(item, lang) for item in args.changes)
    if changes:
        try:
            prof = adjust(prof, changes)
        except ValueError as exc:
            raise CliError(
                message("cli_profile_bad_value", lang, item=args.changes, error=exc)
            ) from None
    changed = bool(args.base or args.reset or changes)
    if changed:
        _save_active(path, prof, args)
    if args.json:
        _print_json(_profile_json(prof), out)
        return EXIT_OK
    for line in profile_lines(prof, lang):
        print(line, file=out)
    if changed:
        print(message("cli_profile_saved", lang), file=out)
    return EXIT_OK


def _shown(value: Any) -> str:
    return value.value if isinstance(value, Enum) else str(value)


def _profile_json(prof: Profile) -> dict[str, Any]:
    return {
        "base": prof.base,
        "selected": matching_builtin(prof),
        "changes": {
            k: _shown(v) if isinstance(v, Enum) else v
            for k, v in profile_changes(prof).items()
        },
        "values": {
            f: _shown(getattr(prof, f))
            if isinstance(getattr(prof, f), Enum)
            else getattr(prof, f)
            for f in PREFERENCES
        },
    }


def _parse_change(item: str, lang: str) -> tuple[str, Any]:
    """``field=value``, with the value read as the field's type; numbers may
    be fractions (``1/1000``)."""
    field, sep, raw = item.partition("=")
    field = field.strip()
    if not sep or field not in PREFERENCES:
        fields = ", ".join(PREFERENCES)
        raise CliError(
            message("cli_profile_bad_change", lang, item=item, fields=fields)
        )
    current = getattr(BUILTIN_PROFILES[DEFAULT_PROFILE], field)
    raw = raw.strip()
    try:
        if isinstance(current, bool):
            if raw.lower() not in ("true", "false", "yes", "no", "1", "0"):
                raise ValueError(raw)
            return field, raw.lower() in ("true", "yes", "1")
        if isinstance(current, Enum):
            kind = type(current)
            if raw not in {str(v.value) for v in kind}:
                allowed = ", ".join(str(v.value) for v in kind)
                raise ValueError(message("cli_profile_allowed", lang, allowed=allowed))
            return field, kind(raw)
        number = Fraction(raw)
        if isinstance(current, int):
            if number.denominator != 1:
                raise ValueError(raw)
            return field, int(number)
        return field, float(number)
    except (ValueError, ZeroDivisionError) as exc:
        raise CliError(
            message("cli_profile_bad_value", lang, item=item, error=exc)
        ) from None


def _save_active(path: Path, prof: Profile, args: argparse.Namespace) -> None:
    """Store the active profile in a data directory, or in the ``profile``
    key of a wallet file (the rest of the file is kept as it was)."""
    lang = args.lang
    if _is_data_dir(path):
        password = _password(args, path)
        with datadir.open_store(path, password, check_config=False) as store:
            store.set_active_profile(prof)
        return
    if is_scenario_file(path):
        raise CliError(message("cli_profile_scenario", lang, path=path))
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if prof == BUILTIN_PROFILES[DEFAULT_PROFILE]:
        data.pop("profile", None)
    else:
        data["profile"] = active_data(prof)
    write_private(path, yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
