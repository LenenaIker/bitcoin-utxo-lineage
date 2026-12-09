"""``tgc coinjoin list|confirm|reject``: the coinjoin candidates."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from thegreycow import datadir
from thegreycow.cli.common import EXIT_OK, CliError, _store
from thegreycow.cli.output import _print_json
from thegreycow.core import CANDIDATE_STATUS, fmt_number, message
from thegreycow.datadir import CandidateRow
from thegreycow.store import CoinjoinStatus
from thegreycow.sync import ChainSource


def add_coinjoin(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc coinjoin``."""
    cj = sub.add_parser("coinjoin", parents=[common], help="coinjoin candidates")
    cj.add_argument("action", choices=["list", "confirm", "reject"])
    cj.add_argument("dir", type=Path)
    cj.add_argument("txid", nargs="?")
    cj.add_argument("--coordinator")
    cj.set_defaults(handler=_cmd_coinjoin)


def _cmd_coinjoin(args: argparse.Namespace, out: TextIO) -> int:
    if args.action != "list":
        return _set_candidate(args, out)
    with _store(args) as store:
        source = ChainSource(store, datadir.config_of(store))
        rows = datadir.candidates(store, source)
    if args.json:
        _candidates_json(rows, out)
    else:
        _candidates_text(rows, args.lang, out)
    return EXIT_OK


def _set_candidate(args: argparse.Namespace, out: TextIO) -> int:
    """``confirm`` or ``reject``: what the user says a candidate is."""
    lang = args.lang
    with _store(args) as store:
        source = ChainSource(store, datadir.config_of(store))
        if args.txid is None:
            raise CliError(message("cli_not_candidate", lang, txid="?"))
        status = (
            CoinjoinStatus.CONFIRMED
            if args.action == "confirm"
            else CoinjoinStatus.REJECTED
        )
        datadir.set_candidate(store, source, args.txid, status, args.coordinator)
        if args.json:
            _print_json({"txid": args.txid, "status": status.value}, out)
        else:
            text = CANDIDATE_STATUS[status.value][lang]
            print(
                message("cli_candidate_set", lang, txid=args.txid, status=text),
                file=out,
            )
        return EXIT_OK


def _candidates_json(rows: Sequence[CandidateRow], out: TextIO) -> None:
    _print_json(
        [
            {
                "txid": r.txid,
                "status": r.status.value,
                "coordinator": r.coordinator,
                "own_inputs": r.own_inputs,
                "foreign_inputs": r.foreign_inputs,
                "k": r.k,
            }
            for r in rows
        ],
        out,
    )


def _candidates_text(rows: Sequence[CandidateRow], lang: str, out: TextIO) -> None:
    if not rows:
        print(message("cli_no_candidates", lang), file=out)
    for row in rows:
        k = ", ".join(f"{n} x {fmt_number(a, lang)}" for a, n in row.k.items())
        print(
            message(
                "cli_candidate",
                lang,
                txid=row.txid,
                status=CANDIDATE_STATUS[row.status.value][lang],
                own=row.own_inputs,
                foreign=row.foreign_inputs,
                k=k,
            ),
            file=out,
        )
