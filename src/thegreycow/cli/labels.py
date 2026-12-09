"""``tgc label`` and ``tgc labels import|export``: the origin of each deposit
and BIP-329 files."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, TextIO

from thegreycow import datadir
from thegreycow.bip329 import (
    LabelWarning,
    WarningKind,
    apply_labels,
    dumps,
    export_records,
    load_labels,
)
from thegreycow.cli.common import (
    EXIT_OK,
    PROFILE_HELP,
    CliError,
    _is_data_dir,
    _open,
    _password,
    _profile,
    _store,
)
from thegreycow.cli.output import _print_json
from thegreycow.core import Suggestion, message, suggestion_lines
from thegreycow.files import write_private


def _cmd_labels_import(args: argparse.Namespace, out: TextIO) -> int:
    wf = _open(args.wallet, args)
    labels = load_labels(args.labels)
    stored = _is_data_dir(args.wallet)
    if stored:
        password = _password(args, args.wallet)
        with datadir.open_store(args.wallet, password, check_config=False) as store:
            datadir.import_labels(store, labels)
    applied = apply_labels(wf.wallet, labels)
    founders = applied.wallet.founders
    kept = set(datadir.kept_until_sync(applied.warnings)) if stored else set()
    if args.json:
        _print_json(
            {
                "records": len(labels.records),
                "assigned": {
                    coin: {
                        "founder": fid,
                        "class": founders[fid].cls.value,
                        "provider": founders[fid].provider,
                    }
                    for coin, fid in sorted(applied.assigned.items())
                },
                "warnings": [_warning_json(w) for w in applied.warnings],
                "kept_until_sync": sorted(kept),
            },
            out,
        )
        return EXIT_OK
    lang = args.lang
    if not applied.assigned:
        print(message("cli_nothing_assigned", lang), file=out)
    for coin, fid in sorted(applied.assigned.items()):
        f = founders[fid]
        provider = f":{f.provider}" if f.provider else ""
        print(
            message(
                "cli_assigned",
                lang,
                coin=coin,
                cls=f.cls.value,
                provider=provider,
                founder=fid,
            ),
            file=out,
        )
    for w in applied.warnings:
        if w.kind is WarningKind.UNKNOWN_REF and w.ref in kept:
            text = message("label_unknown_ref_kept", lang, ref=w.ref)
        else:
            text = _warning_text(w, lang)
        print(f"- {text}", file=out)
    return EXIT_OK


def _with_summary(args: argparse.Namespace) -> bool:
    """Off by default, as in the app.
    ``--no-summary``, the default before v1.0, is still accepted."""
    if args.summary and args.no_summary:
        raise CliError(message("cli_summary_both", args.lang))
    return bool(args.summary)


def add_labels(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc labels``."""
    labels = sub.add_parser("labels", help="BIP-329 labels")
    lsub = labels.add_subparsers(dest="labels_command", required=True)
    imp = lsub.add_parser(
        "import", parents=[common], help="check what a label file assigns"
    )
    imp.add_argument("wallet", type=Path)
    imp.add_argument("labels", type=Path)
    imp.set_defaults(handler=_cmd_labels_import)
    exp = lsub.add_parser("export", parents=[common], help="write labels")
    exp.add_argument("wallet", type=Path)
    exp.add_argument("output", type=Path)
    exp.add_argument("--profile", help=PROFILE_HELP)
    exp.add_argument(
        "--summary",
        action="store_true",
        help="add the genome summary to each label (it reveals the genome to "
        "anyone who sees the file)",
    )
    exp.add_argument("--no-summary", action="store_true", help=argparse.SUPPRESS)
    exp.add_argument("--force", action="store_true", help="overwrite the output")
    exp.set_defaults(handler=_cmd_labels_export)


def _cmd_labels_export(args: argparse.Namespace, out: TextIO) -> int:
    wf = _open(args.wallet, args)
    profile = _profile(wf, args.profile, args.lang)
    if args.output.exists() and not args.force:
        raise CliError(message("cli_exists", args.lang, path=args.output))
    records, warnings = export_records(
        wf.wallet, wf.labels, profile, with_summary=_with_summary(args)
    )
    write_private(args.output, dumps(records))
    all_warnings = [*wf.label_warnings, *warnings]
    if args.json:
        _print_json(
            {
                "path": str(args.output),
                "records": len(records),
                "summary": _with_summary(args),
                "warnings": [_warning_json(w) for w in all_warnings],
            },
            out,
        )
        return EXIT_OK
    lang = args.lang
    print(message("cli_written", lang, n=len(records), path=args.output), file=out)
    if _with_summary(args):
        print(message("cli_summary_reveals", lang), file=out)
    for w in all_warnings:
        print(f"- {_warning_text(w, lang)}", file=out)
    return EXIT_OK


def add_label(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc label``."""
    lab = sub.add_parser("label", parents=[common], help="label a deposit's origin")
    lab.add_argument("dir", type=Path)
    lab.add_argument("ref", nargs="?", help="txid (every own output) or txid:vout")
    lab.add_argument(
        "tag",
        nargs="?",
        help="CLASS or CLASS:provider, e.g. KYC:Kraken; without it, the "
        "suggestions are listed",
    )
    lab.add_argument(
        "--accept",
        type=int,
        nargs="?",
        const=1,
        metavar="N",
        help="label with suggestion N (default 1)",
    )
    lab.set_defaults(handler=_cmd_label)


def _cmd_label(args: argparse.Namespace, out: TextIO) -> int:
    """A tag labels; ``--accept`` takes a suggestion; neither lists them."""
    lang = args.lang
    if args.tag is not None and args.accept is not None:
        raise CliError(message("cli_tag_or_accept", lang))
    if args.ref is None and (args.tag is not None or args.accept is not None):
        raise CliError(message("cli_tag_or_accept", lang))
    with _store(args) as store:
        if args.tag is not None:
            record = datadir.label(store, args.ref, args.tag)
            tag = args.tag
        elif args.accept is not None:
            chosen, record = datadir.accept(store, args.ref, args.accept, lang)
            tag = chosen.tag
        elif args.ref is not None:
            return _print_suggestions(
                {args.ref: datadir.suggestions_for(store, args.ref, lang)},
                args,
                out,
            )
        else:
            return _print_suggestions(datadir.suggestions(store, lang), args, out)
        note = datadir.payjoin_note(store, args.ref, lang)
    if args.json:
        data: dict[str, Any] = {"ref": args.ref, "label": record["label"]}
        if note is not None:
            data["note"] = note
        _print_json(data, out)
    else:
        print(message("cli_labelled", lang, ref=args.ref, tag=tag), file=out)
        if note is not None:
            print(f"- {note}", file=out)
    return EXIT_OK


def _print_suggestions(
    found: Mapping[str, Sequence[Suggestion]], args: argparse.Namespace, out: TextIO
) -> int:
    lang = args.lang
    if args.json:
        _print_json(
            {
                ref: [
                    {
                        "tag": sg.tag,
                        "class": sg.cls.value,
                        "provider": sg.provider,
                        "heuristic": sg.heuristic,
                        "source": sg.source,
                        "reason": sg.reason,
                    }
                    for sg in items
                ]
                for ref, items in found.items()
            },
            out,
        )
        return EXIT_OK
    shown = {ref: items for ref, items in found.items() if items}
    if not shown:
        if args.ref is None:
            print(message("cli_no_suggestions_all", lang), file=out)
        else:
            print(message("cli_no_suggestions", lang, ref=args.ref), file=out)
    for ref, items in shown.items():
        for line in suggestion_lines(ref, items, lang):
            print(line, file=out)
    return EXIT_OK


def _warning_text(w: LabelWarning, lang: str) -> str:
    return message(f"label_{w.kind.value}", lang, ref=w.ref, detail=w.detail)


def _warning_json(w: LabelWarning) -> dict[str, str]:
    return {"kind": w.kind.value, "ref": w.ref, "detail": w.detail}
