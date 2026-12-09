"""``tgc reveal``: coins and addresses someone else knows are yours."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, TextIO

from thegreycow import datadir, revdata
from thegreycow.cli.common import EXIT_OK, _store
from thegreycow.cli.output import _print_json
from thegreycow.core import message
from thegreycow.sync import ChainSource


def add_reveal(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc reveal``: mark revealed coins, list or undo revelations."""
    rev = sub.add_parser(
        "reveal",
        parents=[common],
        help="mark coins or addresses others know are yours",
        description=(
            "Without NAME, list the revelations. With NAME, put the given "
            "references (addresses, txid:vout or txid) in that revelation; "
            "those that are not of the wallet are counted and not kept."
        ),
    )
    rev.add_argument("dir", type=Path)
    rev.add_argument(
        "name", nargs="?", help="e.g. leak-2025: lowercase, digits, dashes"
    )
    rev.add_argument(
        "refs", nargs="*", metavar="REF", help="address, txid:vout or txid"
    )
    rev.add_argument(
        "--file",
        help="text (one per line) or CSV (first reference of each row); "
        "'-' reads standard input, after the password line with --password-stdin",
    )
    rev.add_argument("--drop", action="store_true", help="undo revelation NAME")
    rev.set_defaults(handler=_cmd_reveal)


def _cmd_reveal(args: argparse.Namespace, out: TextIO) -> int:
    lang = args.lang
    with _store(args) as store:
        if args.name is None:
            found = revdata.revelations(store.load().wallet, store.labels())
            return _print_list(args, found, out)
        if args.drop:
            n = revdata.drop(store, args.name)
            if args.json:
                _print_json({"name": args.name, "dropped": n}, out)
            else:
                print(
                    message("cli_reveal_dropped", lang, name=args.name, n=n), file=out
                )
            return EXIT_OK
        table: list[list[str]] = [[r] for r in args.refs]
        if args.file is not None:
            if args.file == "-":
                text = sys.stdin.read()
            else:
                text = Path(args.file).read_text(encoding="utf-8-sig")
            table += revdata.rows(text)
        source = ChainSource(store, datadir.config_of(store))
        count = revdata.reveal(store, source, args.name, table)
        mine = (
            next(
                r
                for r in revdata.revelations(store.load().wallet, store.labels())
                if r.name == args.name
            )
            if count.added or count.already
            else None
        )
    if args.json:
        data = {"name": args.name, **revdata.count_data(count)}
        if mine is not None:
            data.update(coins=mine.coins, unspent=mine.unspent)
        _print_json(data, out)
        return EXIT_OK
    print(
        message(
            "cli_reveal_done",
            lang,
            name=args.name,
            added=count.added,
            already=count.already,
        ),
        file=out,
    )
    if count.foreign:
        print(message("cli_reveal_foreign", lang, n=count.foreign), file=out)
    if count.malformed:
        print(message("cli_reveal_malformed", lang, n=count.malformed), file=out)
    if mine is not None:
        print(
            message("cli_reveal_coins", lang, coins=mine.coins, unspent=mine.unspent),
            file=out,
        )
    return EXIT_OK


def _print_list(
    args: argparse.Namespace, found: list[revdata.Revelation], out: TextIO
) -> int:
    if args.json:
        _print_json(
            [
                {"name": r.name, "refs": r.refs, "coins": r.coins, "unspent": r.unspent}
                for r in found
            ],
            out,
        )
        return EXIT_OK
    if not found:
        print(message("cli_reveal_none", args.lang), file=out)
    for r in found:
        print(
            message(
                "cli_reveal_row",
                args.lang,
                name=r.name,
                refs=r.refs,
                coins=r.coins,
                unspent=r.unspent,
            ),
            file=out,
        )
    return EXIT_OK
