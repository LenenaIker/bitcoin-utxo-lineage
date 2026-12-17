"""Command line entry point (``tgc``).

    tgc init   <dir> --descriptor D|- [--descriptor D2] [--network N]
               [--peer IP[:PORT] ...] [--birthday HEIGHT] | [--electrum URL]
    tgc init   <dir> --fingerprint F --xpub segwit:X [--xpub taproot:Y]
               [--wallet standard|wasabi] [--path KIND:PATH] ...
               [--proxy auto|none|IP:PORT] [--allow-clearnet]
    tgc net    <dir> [--proxy P] [--peer IP[:PORT] ... | --no-peers]
               [--allow-clearnet | --deny-clearnet]
    tgc sync   <dir>
    tgc label  <dir> <txid[:vout]> <CLASS[:provider]>
    tgc label  <dir> [<txid[:vout]>] [--accept [N]]   (class suggestions)
    tgc coinjoin list|confirm|reject <dir> [<txid>] [--coordinator NAME]
    tgc send   <dir> --to ADDR --amount SATS --feerate F [--profile P] [--psbt OUT]
    tgc send   <dir> --to ADDR --max --feerate F [--profile P] [--psbt OUT]
    tgc max    <wallet> --feerate F [--profile P] [--to ADDR]
    tgc eval   <wallet> --coins m1,m2 [--profile P] [--to ADDR] [--coinjoin]
    tgc genome <wallet> <coin> [--profile P]
    tgc profile <wallet> [--base B] [--reset] [--set FIELD=VALUE ...]
    tgc labels import <wallet> <labels.jsonl>
    tgc labels export <wallet> <out.jsonl> [--summary] [--force]
    tgc reveal <dir> [NAME [REF ...] [--file F|-] | NAME --drop]
    tgc demo   [<wallet.yaml> | <dir>]   (needs the gui extra: Qt)
    tgc gui    <dir>                     (a real wallet; creates <dir> if new)
    tgc roundtrip new    <dir> ID --kind K --return ADDR
    tgc roundtrip plan   <wallet> --amount SATS --feerate F [--kind K] [--profile P]
    tgc roundtrip send   <dir> ID --coin COIN --to ADDR --feerate F [--psbt OUT]
    tgc roundtrip return <dir> ID <txid:vout>
    tgc roundtrip list   <wallet>
    tgc roundtrip drop   <dir> ID
    tgc roundtrip config <dir> [--min-wait N] [--tolerance PCT]
                         [--min-amount SATS] [--offer block|serious|profile]
                         [--planned SATS|none]
                         [--fee KIND=PCT[+SATS]|KIND=default ...]
    tgc passwd  <dir>                    (change the password)
    tgc encrypt <dir> [--yes]            (encrypt a data directory of v0.2 to v0.6)

``<wallet>`` is a data directory (``tgc init``), a YAML wallet file or a
scenario file (the examples of ``tgc demo``). Without ``--profile``, every
command uses the wallet's active profile (``tgc profile``).
A data directory is encrypted: its password is asked on the terminal, or
read from the first line of standard input with ``--password-stdin`` (the
new one goes on the next line for ``passwd``). It may be empty.
Readable output by default, ``--json`` for scripts. Exit status: 0, or 1
when ``eval`` blocks the spend or ``send`` finds no combination, or 2 on a
usage or file error.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from typing import TextIO

from thegreycow import __version__
from thegreycow.bip329 import LabelFileError
from thegreycow.cli.apps import add_demo, add_gui
from thegreycow.cli.coinjoin import add_coinjoin
from thegreycow.cli.common import EXIT_BLOCKED, EXIT_ERROR, EXIT_OK, CliError
from thegreycow.cli.cuts import add_cut
from thegreycow.cli.help_es import argparse_texts, translate
from thegreycow.cli.labels import add_label, add_labels
from thegreycow.cli.reveal import add_reveal
from thegreycow.cli.setup import add_encrypt, add_init, add_net, add_passwd, add_sync
from thegreycow.cli.spend import (
    add_eval,
    add_exclusions,
    add_genome,
    add_max,
    add_pockets,
    add_profile,
    add_send,
)
from thegreycow.core import DEFAULT_LANG, LANGS, message
from thegreycow.errors import LocalizedError
from thegreycow.psbt import PsbtError
from thegreycow.store import StoreError
from thegreycow.wallet_file import WalletFileError

__all__ = ["EXIT_BLOCKED", "EXIT_ERROR", "EXIT_OK", "CliError", "main"]


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    lang = _lang_of(argv)
    with argparse_texts(lang):
        parser = _parser(lang)
        args = parser.parse_args(argv)
        if args.command is None:
            parser.print_help()
            return EXIT_OK
    out: TextIO = sys.stdout
    try:
        result: int = args.handler(args, out)
        return result
    except CliError as exc:
        print(message("cli_error", args.lang, error=exc), file=sys.stderr)
    except LocalizedError as exc:
        error = exc.text(args.lang)
        print(message("cli_error", args.lang, error=error), file=sys.stderr)
    except (
        WalletFileError,
        LabelFileError,
        StoreError,
        PsbtError,
    ) as exc:
        print(message("cli_error", args.lang, error=exc), file=sys.stderr)
    except OSError as exc:
        error = f"{exc.filename}: {exc.strerror}"
        print(message("cli_error", args.lang, error=error), file=sys.stderr)
    return EXIT_ERROR


def _lang_of(argv: Sequence[str]) -> str:
    """The ``--lang`` of ``argv``, read before parsing: ``--help`` is
    answered as soon as it is seen, in the language of its help texts."""
    for n, arg in enumerate(argv):
        if arg == "--":
            break
        value = None
        if arg == "--lang" and n + 1 < len(argv):
            value = argv[n + 1]
        elif arg.startswith("--lang="):
            value = arg.partition("=")[2]
        if value in LANGS:
            return value
    return DEFAULT_LANG


def _parser(lang: str = DEFAULT_LANG) -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    common.add_argument(
        "--lang", choices=LANGS, default=DEFAULT_LANG, help="language of the output"
    )
    common.add_argument(
        "--password-stdin",
        action="store_true",
        help="read the data directory's password from standard input",
    )

    parser = argparse.ArgumentParser(
        prog="tgc", description="TheGreyCow: UTXO lineage engine"
    )
    parser.add_argument("--version", action="version", version=f"tgc {__version__}")
    sub = parser.add_subparsers(dest="command")

    add_init(sub, common)
    add_net(sub, common)
    add_sync(sub, common)
    add_label(sub, common)
    add_passwd(sub, common)
    add_encrypt(sub, common)
    add_demo(sub, common)
    add_gui(sub, common)
    add_coinjoin(sub, common)
    add_send(sub, common)
    add_max(sub, common)
    add_pockets(sub, common)
    add_exclusions(sub, common)
    add_eval(sub, common)
    add_genome(sub, common)
    add_profile(sub, common)
    add_cut(sub, common)
    add_labels(sub, common)
    add_reveal(sub, common)
    translate(parser, lang)
    return parser


# Commands


# Commands on a data directory


# Helpers
