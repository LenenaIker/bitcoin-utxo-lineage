"""What the commands share: exit statuses, the user error, opening a wallet
or a data directory, passwords and confirmations, the profile and the
coins left out."""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Sequence
from pathlib import Path

from thegreycow import datadir
from thegreycow.core import Profile, Wallet, message
from thegreycow.examples import is_scenario_file, load_scenario
from thegreycow.store import DB_NAME, Store, StoreError
from thegreycow.wallet_file import WalletFile, load

EXIT_OK = 0


EXIT_BLOCKED = 1


EXIT_ERROR = 2


PROFILE_HELP = "a built-in or named profile (default: the wallet's active one)"


class CliError(Exception):
    """A user error, already worded for the user."""


def _exclusions(wallet: Wallet, coins: Sequence[str], lang: str) -> frozenset[str]:
    """``--exclude`` coins, each a spendable coin of the wallet."""
    spendable = set(wallet.unspent())
    for coin in coins:
        if coin not in spendable:
            raise CliError(message("cli_exclude_unknown", lang, coin=coin))
    return frozenset(coins)


def _is_data_dir(path: Path) -> bool:
    return path.is_dir()


def _open(path: Path, args: argparse.Namespace) -> WalletFile:
    """A data directory, a YAML wallet file or a scenario file (an example
    of the demo: a wallet file with cases)."""
    if _is_data_dir(path):
        if not (path / DB_NAME).exists():
            raise StoreError(f"{path}: not a data directory (tgc init)")
        password = _password(args, path)
        with datadir.open_store(path, password, check_config=False) as store:
            return store.load()
    if is_scenario_file(path):
        return load_scenario(path).wallet_file
    return load(path)


def _store(args: argparse.Namespace) -> Store:
    return datadir.open_store(args.dir, _password(args, args.dir))


def _password(args: argparse.Namespace, path: Path) -> str:
    """The password of the data directory ``path``, asked once per command.
    A plain store of v0.2 to v0.6 needs none, and is warned about."""
    cache: dict[Path, str] = vars(args).setdefault("_passwords", {})
    key = path.resolve()
    if key not in cache:
        if datadir.is_plain(path):
            print(message("cli_plain_store", args.lang, path=path), file=sys.stderr)
            cache[key] = ""
        elif not datadir.has_store(path):
            cache[key] = ""  # opening it fails with its own message
        else:
            prompt = message("cli_password_prompt", args.lang, path=path)
            cache[key] = _ask(args, prompt)
    return cache[key]


def _new_password(args: argparse.Namespace, path: Path) -> str:
    """A new password: twice on the terminal, once with --password-stdin."""
    if args.password_stdin:
        password = _stdin_line(args)
    else:
        password = _ask(args, message("cli_password_new", args.lang, path=path))
        again = _ask(args, message("cli_password_repeat", args.lang))
        if again != password:
            raise CliError(message("cli_password_mismatch", args.lang))
    if not password:
        print(message("cli_no_password", args.lang, path=path), file=sys.stderr)
    return password


def _ask(args: argparse.Namespace, prompt: str) -> str:
    if args.password_stdin:
        return _stdin_line(args)
    password = _tty_password(prompt)
    if password is None:
        raise CliError(message("cli_password_no_tty", args.lang))
    return password


def _tty_password(prompt: str) -> str | None:
    """Asked on the terminal without echo; None when there is none."""
    if not sys.stdin.isatty():
        return None
    return getpass.getpass(prompt)


def _stdin_line(args: argparse.Namespace) -> str:
    line = sys.stdin.readline()
    if not line:
        raise CliError(message("cli_password_stdin_empty", args.lang))
    return line.rstrip("\r\n")


def _confirm(prompt: str) -> bool | None:
    """Yes or no on the terminal; None when there is none."""
    if not sys.stdin.isatty():
        return None
    answer = input(prompt).strip().lower()
    return answer in {"s", "si", "sí", "y", "yes"}


def _pending(path: Path, args: argparse.Namespace) -> frozenset[str]:
    """Coinjoin candidates still pending in a data directory; a wallet file
    has none."""
    if not _is_data_dir(path):
        return frozenset()
    password = _password(args, path)
    with datadir.open_store(path, password, check_config=False) as store:
        return datadir.pending(store)


def _profile(wf: WalletFile, name: str | None, lang: str) -> Profile:
    """``--profile`` if given, else the wallet's active profile."""
    if name is None:
        return wf.active
    if name not in wf.profiles:
        available = ", ".join(sorted(wf.profiles))
        raise CliError(
            message("cli_unknown_profile", lang, profile=name, available=available)
        )
    return wf.profiles[name]
