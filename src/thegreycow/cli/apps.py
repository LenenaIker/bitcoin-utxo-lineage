"""``tgc demo`` and ``tgc gui``: the desktop apps (they need the gui extra)."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, TextIO

from thegreycow.cli.common import CliError
from thegreycow.core import message
from thegreycow.gui import QT_MODULES


def add_demo(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc demo``."""
    demo = sub.add_parser(
        "demo", parents=[common], help="desktop demo simulator (needs Qt)"
    )
    demo.add_argument(
        "wallet",
        nargs="?",
        type=Path,
        help="wallet or scenario file, or a directory of them (default: examples)",
    )
    demo.set_defaults(handler=_cmd_demo)


def _cmd_demo(args: argparse.Namespace, out: TextIO) -> int:
    """Open the demo on an in-memory copy; nothing is written back."""
    if args.wallet is not None and not args.wallet.exists():
        raise CliError(message("cli_no_such_path", args.lang, path=args.wallet))
    try:
        from thegreycow.gui import app
    except ImportError as exc:
        if exc.name and exc.name.split(".")[0] in QT_MODULES:
            raise CliError(message("cli_no_qt", args.lang)) from None
        raise
    return app.main(args.wallet, args.lang)


def add_gui(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc gui``."""
    gui = sub.add_parser(
        "gui", parents=[common], help="desktop app on a data directory (needs Qt)"
    )
    gui.add_argument("dir", type=Path, help="data directory (asked for if new)")
    gui.set_defaults(handler=_cmd_gui)


def _cmd_gui(args: argparse.Namespace, out: TextIO) -> int:
    """Open the app on a data directory; offer to create it if it is new."""
    if args.dir.exists() and not args.dir.is_dir():
        raise CliError(message("cli_not_initialized", args.lang, path=args.dir))
    try:
        from thegreycow.gui import wallet
    except ImportError as exc:
        if exc.name and exc.name.split(".")[0] in QT_MODULES:
            raise CliError(message("cli_no_qt", args.lang)) from None
        raise
    return wallet.main(args.dir, args.lang)
