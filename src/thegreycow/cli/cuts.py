"""``tgc roundtrip``: when to send coins out through a service that breaks the
trail and back, and which ones. The code and the labels call it a cut."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from thegreycow import cutdata, datadir
from thegreycow.cli.common import (
    EXIT_BLOCKED,
    EXIT_OK,
    PROFILE_HELP,
    CliError,
    _exclusions,
    _open,
    _profile,
    _store,
)
from thegreycow.cli.output import _cut_plan_json, _print_json
from thegreycow.core import (
    CutFee,
    CutKind,
    CutOffer,
    Report,
    Settings,
    Verdict,
    cut_offer,
    cut_statuses,
    evaluate_cut,
    families,
    family_lines,
    fmt_number,
    max_without_cut,
    message,
    needed_line,
    not_needed_line,
    plan_cuts,
    plan_lines,
    settings_lines,
    status_lines,
)
from thegreycow.psbt import Built
from thegreycow.sync import ChainSource


def add_cut(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc roundtrip``."""
    cut = sub.add_parser(
        "roundtrip",
        help="roundtrips through a service that breaks the trail: when and which coins",
    )
    csub = cut.add_subparsers(dest="roundtrip_command", required=True)
    kinds = [k.value for k in CutKind]

    new = csub.add_parser("new", parents=[common], help="create a roundtrip")
    new.add_argument("dir", type=Path)
    new.add_argument("id", help="short id: lowercase, digits, dashes")
    new.add_argument("--kind", choices=kinds, required=True)
    new.add_argument(
        "--return",
        dest="address",
        required=True,
        help="a new address of your wallet for the return",
    )
    new.set_defaults(handler=_cmd_cut_new)

    plan = csub.add_parser(
        "plan", parents=[common], help="which coins to send on a roundtrip"
    )
    plan.add_argument("wallet", type=Path, help="data directory or wallet file")
    plan.add_argument("--amount", type=int, required=True, help="sats to pay")
    plan.add_argument("--feerate", type=float, required=True, help="sat/vB")
    plan.add_argument("--kind", choices=kinds, default=CutKind.FEDIMINT.value)
    plan.add_argument("--profile", help=PROFILE_HELP)
    plan.add_argument(
        "--exclude", action="append", default=[], metavar="COIN", help="repeatable"
    )
    plan.set_defaults(handler=_cmd_cut_plan)

    send = csub.add_parser(
        "send", parents=[common], help="send one coin on a roundtrip"
    )
    send.add_argument("dir", type=Path)
    send.add_argument("id")
    send.add_argument("--coin", required=True, help="txid:vout")
    send.add_argument("--to", dest="destination", required=True)
    send.add_argument("--feerate", type=float, required=True, help="sat/vB")
    send.add_argument("--profile", help=PROFILE_HELP)
    send.add_argument("--psbt", type=Path, help="write the PSBT here (base64)")
    send.add_argument("--binary", action="store_true", help="write a binary PSBT")
    send.add_argument("--force", action="store_true", help="overwrite the PSBT file")
    send.set_defaults(handler=_cmd_cut_send)

    back = csub.add_parser("return", parents=[common], help="mark a return")
    back.add_argument("dir", type=Path)
    back.add_argument("id")
    back.add_argument("ref", help="txid:vout of the deposit that came back")
    back.set_defaults(handler=_cmd_cut_return)

    lst = csub.add_parser(
        "list", parents=[common], help="the roundtrips and their state"
    )
    lst.add_argument("wallet", type=Path, help="data directory or wallet file")
    lst.set_defaults(handler=_cmd_cut_list)

    drop = csub.add_parser("drop", parents=[common], help="forget an unsent roundtrip")
    drop.add_argument("dir", type=Path)
    drop.add_argument("id")
    drop.set_defaults(handler=_cmd_cut_drop)

    cfg = csub.add_parser("config", parents=[common], help="roundtrip settings")
    cfg.add_argument("dir", type=Path)
    cfg.add_argument("--min-wait", help="blocks, or 'default'")
    cfg.add_argument("--tolerance", help="percent, or 'default'")
    cfg.add_argument("--min-amount", help="sats, or 'default'")
    cfg.add_argument("--offer", choices=["block", "serious", "profile"])
    cfg.add_argument("--planned", help="sats of a large payment, or 'none'")
    cfg.add_argument(
        "--fee",
        action="append",
        default=[],
        metavar="KIND=PCT[+SATS]",
        help="e.g. monero=2.5 or fedimint=0.3+500, or KIND=default",
    )
    cfg.set_defaults(handler=_cmd_cut_config)


def _cmd_cut_new(args: argparse.Namespace, out: TextIO) -> int:
    with _store(args) as store:
        source = ChainSource(store, datadir.config_of(store))
        cutdata.new_cut(store, source, args.id, CutKind(args.kind), args.address)
    if args.json:
        _print_json({"id": args.id, "kind": args.kind, "address": args.address}, out)
    else:
        text = message(
            "cli_cut_created",
            args.lang,
            id=args.id,
            kind=args.kind,
            address=args.address,
        )
        print(text, file=out)
    return EXIT_OK


def _cmd_cut_plan(args: argparse.Namespace, out: TextIO) -> int:
    lang = args.lang
    wf = _open(args.wallet, args)
    wallet = wf.wallet
    profile = _profile(wf, args.profile, lang)
    exclude = _exclusions(wallet, args.exclude, lang)
    kind = CutKind(args.kind)
    plans = plan_cuts(wallet, profile, args.amount, args.feerate, kind, exclude=exclude)
    plan = plans[0] if plans else None
    fams = families(wallet)
    best = max_without_cut(wallet, profile, args.feerate, exclude=exclude)
    note = not_needed_line(wallet.settings, profile.base, args.amount, best, lang)
    needed = note is None
    if args.json:
        _print_json(
            {
                "needed": needed,
                "plan": _cut_plan_json(plan),
                "alternatives": [_cut_plan_json(p) for p in plans[1:]],
                "families": [
                    {
                        "round": f.round,
                        "coins": list(f.coins),
                        "value": f.value,
                        "share": f.share,
                    }
                    for f in fams
                ],
            },
            out,
        )
        return EXIT_OK if plan else EXIT_BLOCKED
    if note is not None:
        print(note, file=out)
    if plan is None:
        print(
            message("cli_cut_plan_none", lang, amount=fmt_number(args.amount, lang)),
            file=out,
        )
    else:
        why = needed_line(plan, wallet.settings, profile.base, args.amount, best, lang)
        if why is not None:
            print(why, file=out)
        report = evaluate_cut(wallet, plan.coins, profile, lang=lang)
        for line in plan_lines(plan, args.amount, report, lang):
            print(line, file=out)
        print(message("cli_cut_plan_hint", lang), file=out)
    for line in family_lines(fams, lang):
        print(line, file=out)
    return EXIT_OK if plan else EXIT_BLOCKED


@dataclass(frozen=True)
class _CutSent:
    """What ``tgc roundtrip send`` checked and built, for its two outputs."""

    report: Report
    built: Built | None
    amount: int
    psbt_text: str | None


def _cmd_cut_send(args: argparse.Namespace, out: TextIO) -> int:
    sent = _cut_send(args)
    if args.json:
        _cut_send_json(sent, args, out)
        return EXIT_OK if sent.built else EXIT_BLOCKED
    return _cut_send_text(sent, args, out)


def _cut_send(args: argparse.Namespace) -> _CutSent:
    """Check the coin for the cut, build its PSBT and write it if
    ``--psbt``."""
    lang = args.lang
    if args.psbt is not None and args.psbt.exists() and not args.force:
        raise CliError(message("cli_exists", lang, path=args.psbt))
    with _store(args) as store:
        config = datadir.config_of(store)
        wf = store.load()
        profile = _profile(wf, args.profile, lang)
        source = ChainSource(store, config)
        report, built, amount = cutdata.send_to_cut(
            store,
            source,
            profile,
            args.id,
            args.coin,
            args.destination,
            args.feerate,
            lang,
        )
    psbt_text = built.psbt.serialize() if built else None
    if built is not None and args.psbt is not None:
        datadir.write_psbt(built, args.psbt, binary=args.binary)
    return _CutSent(report, built, amount, psbt_text)


def _cut_send_json(sent: _CutSent, args: argparse.Namespace, out: TextIO) -> None:
    report, built = sent.report, sent.built
    _print_json(
        {
            "id": args.id,
            "coin": args.coin,
            "amount": sent.amount,
            "verdict": report.verdict.name.lower(),
            "rules": sorted(report.rules),
            "explanations": list(report.explanations),
            "txid": built.txid if built else None,
            "psbt": sent.psbt_text if args.psbt is None else str(args.psbt),
        },
        out,
    )


def _cut_send_text(sent: _CutSent, args: argparse.Namespace, out: TextIO) -> int:
    lang = args.lang
    report, built = sent.report, sent.built
    if built is None:
        print(message("cli_cut_blocked", lang, coin=args.coin, id=args.id), file=out)
        for text in report.explanations:
            print(f"- {text}", file=out)
        if report.verdict is not Verdict.BLOCK:
            print(f"- {message('cli_cut_too_small', lang, coin=args.coin)}", file=out)
        return EXIT_BLOCKED
    head = message(
        "cli_cut_sending",
        lang,
        coin=args.coin,
        amount=fmt_number(sent.amount, lang),
        id=args.id,
    )
    print(head, file=out)
    for text in report.explanations:
        print(f"- {text}", file=out)
    if args.psbt is None:
        print(sent.psbt_text, file=out)
    else:
        print(
            message("cli_cut_psbt", lang, path=args.psbt, txid=built.txid),
            file=out,
        )
    print(message("cut_hot_wallet", lang, cut=args.id), file=out)
    return EXIT_OK


def _cmd_cut_return(args: argparse.Namespace, out: TextIO) -> int:
    with _store(args) as store:
        cutdata.mark_return(store, args.id, args.ref)
    if args.json:
        _print_json({"id": args.id, "ref": args.ref}, out)
    else:
        print(
            message("cli_cut_returned", args.lang, coin=args.ref, id=args.id), file=out
        )
    return EXIT_OK


def _cmd_cut_drop(args: argparse.Namespace, out: TextIO) -> int:
    with _store(args) as store:
        cutdata.drop_cut(store, args.id)
    if args.json:
        _print_json({"id": args.id, "dropped": True}, out)
    else:
        print(message("cli_cut_dropped", args.lang, id=args.id), file=out)
    return EXIT_OK


def _cmd_cut_list(args: argparse.Namespace, out: TextIO) -> int:
    lang = args.lang
    wf = _open(args.wallet, args)
    wallet = wf.wallet
    statuses = cut_statuses(wallet)
    amounts = {out_id: o.amount for out_id, (_tx, o) in wallet.outputs().items()}
    if args.json:
        _print_json(
            [
                {
                    "id": st.cut.id,
                    "kind": st.cut.kind.value,
                    "state": st.state.value,
                    "quality": st.quality.value,
                    "reasons": [r.value for r in st.reasons],
                    "wait": st.wait,
                    "addresses": list(st.cut.addresses),
                    "to_send": list(st.unspent_sent),
                    "sent": [
                        {"coin": o.coin, "tx": o.tx, "paid": o.paid, "height": o.height}
                        for o in st.outgoing
                    ],
                    "returns": [
                        {
                            "tx": r.tx,
                            "coins": list(r.coins),
                            "amount": r.amount,
                            "height": r.height,
                        }
                        for r in st.returning
                    ],
                }
                for st in statuses.values()
            ],
            out,
        )
        return EXIT_OK
    if not statuses:
        print(message("cli_cut_none", lang), file=out)
    for st in statuses.values():
        for line in status_lines(st, wallet.settings, amounts, lang):
            print(line, file=out)
    return EXIT_OK


def _cmd_cut_config(args: argparse.Namespace, out: TextIO) -> int:
    changes = _cut_changes(args)
    with _store(args) as store:
        settings = (
            cutdata.configure(store, changes)
            if changes
            else store.load_wallet().settings
        )
        base = store.active_profile().base
    if args.json:
        _cut_config_json(settings, base, out)
        return EXIT_OK
    for line in settings_lines(settings, base, args.lang):
        print(line, file=out)
    return EXIT_OK


def _cut_changes(args: argparse.Namespace) -> dict[str, Any]:
    """The settings ``tgc roundtrip config`` was asked to change, read from its
    options; ``None`` puts a setting back to its default."""
    lang = args.lang
    changes: dict[str, Any] = {}

    def number(raw: str, name: str, scale: float = 1.0) -> float | None:
        if raw.lower() in ("default", "none"):
            return None
        try:
            return float(raw) * scale
        except ValueError:
            raise CliError(message("cli_cut_bad_setting", lang, setting=name)) from None

    for key, raw in (
        ("min_wait", args.min_wait),
        ("min_amount", args.min_amount),
        ("planned", args.planned),
    ):
        if raw is not None:
            value = number(raw, key)
            changes[key] = None if value is None else int(value)
    if args.tolerance is not None:
        changes["tolerance"] = number(args.tolerance, "tolerance", 0.01)
    if args.offer is not None:
        changes["offer"] = None if args.offer == "profile" else CutOffer(args.offer)
    fees: dict[CutKind, CutFee | None] = {}
    for item in args.fee:
        kind_text, sep, spec = item.partition("=")
        try:
            kind = CutKind(kind_text.strip())
        except ValueError:
            raise CliError(message("cli_cut_bad_setting", lang, setting=item)) from None
        if not sep:
            raise CliError(message("cli_cut_bad_setting", lang, setting=item))
        if spec.strip().lower() == "default":
            fees[kind] = None
            continue
        pct, _, fixed = spec.partition("+")
        try:
            fee = CutFee(float(pct) / 100, int(fixed) if fixed else 0)
        except ValueError:
            raise CliError(message("cli_cut_bad_setting", lang, setting=item)) from None
        if not 0 <= fee.rate < 1 or fee.fixed < 0:
            raise CliError(message("cli_cut_bad_setting", lang, setting=item))
        fees[kind] = fee
    if fees:
        changes["fees"] = fees
    return changes


def _cut_config_json(settings: Settings, base: str, out: TextIO) -> None:
    _print_json(
        {
            "min_wait_blocks": settings.cut_min_wait_blocks,
            "amount_tolerance": settings.cut_amount_tolerance,
            "min_amount": settings.cut_min_amount,
            "offer": cut_offer(settings, base).value,
            "planned_payment": settings.planned_payment,
            "fees": {
                k.value: {"rate": f.rate, "fixed": f.fixed}
                for k, f in settings.cut_fees.items()
            },
        },
        out,
    )
