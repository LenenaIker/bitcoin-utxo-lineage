"""``tgc init``, ``net``, ``sync``, ``passwd`` and ``encrypt``: creating a data
directory, reaching the chain and its password."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, TextIO

from thegreycow import datadir, net
from thegreycow.accounts import KINDS, WALLETS, Account, account_path, compose
from thegreycow.cbf import ChainError, Progress
from thegreycow.cli.common import (
    EXIT_OK,
    CliError,
    _confirm,
    _new_password,
    _password,
    _store,
)
from thegreycow.cli.output import _print_json
from thegreycow.core import (
    DEFAULT_LONG_TERM_FEERATE,
    CutOffer,
    CutState,
    SyncWarning,
    cut_offer,
    cut_statuses,
    fmt_number,
    max_spend,
    message,
    offered_max,
    plan_cut,
    quality_text,
    sync_warning_text,
)
from thegreycow.sync import (
    NETWORKS,
    ChainConfig,
    DescriptorError,
    SourceKind,
    load_config,
    save_config,
    sync,
)
from thegreycow.wallet_file import WalletFile


def _stdin_keys(args: argparse.Namespace) -> None:
    """``--descriptor -`` and ``--xpub KIND:-`` read the value from the
    standard input, one line each in the order given, so it stays out of
    the shell history and of ``ps``. On a terminal each one is asked for;
    with ``--password-stdin`` the password is the line after them."""
    tty = sys.stdin.isatty()

    def read(key: str, **fields: str) -> str:
        if tty:
            print(message(key, args.lang, **fields), end="", file=sys.stderr)
            sys.stderr.flush()
        line = sys.stdin.readline().strip()
        if not line:
            raise CliError(message("cli_stdin_key_empty", args.lang))
        return line

    if args.descriptor:
        args.descriptor = [
            read("cli_paste_descriptor") if d == "-" else d for d in args.descriptor
        ]
    if args.xpub:
        values = []
        for item in args.xpub:
            kind, sep, value = item.partition(":")
            if sep and value == "-":
                item = f"{kind}:{read('cli_paste_xpub', kind=kind)}"
            values.append(item)
        args.xpub = values


def add_init(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc init``."""
    ini = sub.add_parser("init", parents=[common], help="create a data directory")
    ini.add_argument("dir", type=Path)
    ini.add_argument(
        "--descriptor",
        action="append",
        help="public two-path descriptor (repeat for each account); - reads it "
        "from the standard input, out of the shell history",
    )
    ini.add_argument(
        "--fingerprint", help="master fingerprint, with --xpub instead of descriptors"
    )
    ini.add_argument(
        "--xpub",
        action="append",
        metavar="KIND:XPUB",
        help="account xpub, KIND segwit or taproot (repeat for each account); "
        "KIND:- reads it from the standard input, out of the shell history",
    )
    ini.add_argument(
        "--wallet",
        choices=WALLETS,
        default="standard",
        help="preset for the key origin path of each --xpub",
    )
    ini.add_argument(
        "--path",
        action="append",
        metavar="KIND:PATH",
        help="key origin path of an --xpub instead of the preset, like 84h/0h/0h",
    )
    ini.add_argument(
        "--electrum",
        help="read the chain from this Electrum server, like tcp://127.0.0.1:50001 "
        "(default: compact block filters from Bitcoin nodes)",
    )
    ini.add_argument(
        "--peer",
        action="append",
        metavar="IP[:PORT]",
        help="a node that serves compact block filters (IP addresses only; "
        "default: the nodes the DNS seeds give)",
    )
    ini.add_argument(
        "--birthday",
        type=int,
        metavar="HEIGHT",
        help="mainnet: no transaction before this block (the first sync is shorter)",
    )
    ini.add_argument(
        "--proxy",
        default=net.AUTO,
        metavar="auto|none|IP:PORT",
        help="SOCKS5 proxy (default auto: Tor on 127.0.0.1:9050 or 9150 when "
        "it answers)",
    )
    ini.add_argument(
        "--allow-clearnet",
        action="store_true",
        help="a remote Electrum server may be used without Tor (it sees your IP)",
    )
    ini.add_argument("--network", choices=sorted(NETWORKS), default="bitcoin")
    ini.add_argument("--stop-gap", type=int, default=200)
    ini.set_defaults(handler=_cmd_init)


def _cmd_init(args: argparse.Namespace, out: TextIO) -> int:
    _stdin_keys(args)
    composed = args.fingerprint is not None or bool(args.xpub)
    if composed == bool(args.descriptor):
        raise CliError(message("cli_init_keys", args.lang))
    if composed:
        descriptors = compose(args.fingerprint or "", _accounts(args), args.network)
    else:
        if args.path:
            raise CliError(message("cli_init_keys", args.lang))
        descriptors = tuple(args.descriptor)
    config = ChainConfig(
        descriptors=descriptors,
        network=args.network,
        electrum=args.electrum,
        stop_gap=args.stop_gap,
        peers=tuple(args.peer or ()),
        birthday=args.birthday,
        proxy=net.parse_proxy(args.proxy),
        clearnet=args.allow_clearnet,
    )
    if datadir.has_store(args.dir):
        password = _password(args, args.dir)
    else:
        password = _new_password(args, args.dir)
    datadir.create(args.dir, config, password)
    if args.json:
        payload: dict[str, Any] = {
            "path": str(args.dir),
            "descriptors": len(descriptors),
        }
        if composed:
            payload["composed"] = list(descriptors)
        _print_json(payload, out)
        return EXIT_OK
    if composed:
        print(message("cli_composed", args.lang), file=out)
        for d in descriptors:
            print(f"  {d}", file=out)
    text = message(
        "cli_initialized",
        args.lang,
        path=args.dir,
        n=len(descriptors),
        network=args.network,
    )
    print(text, file=out)
    return EXIT_OK


def _kind_value(text: str, option: str) -> tuple[str, str]:
    kind, sep, value = text.partition(":")
    if not sep or kind not in KINDS or not value:
        raise DescriptorError("desc_kind_value", option=option, kind=kind)
    return kind, value


def _accounts(args: argparse.Namespace) -> tuple[Account, ...]:
    xpubs = [_kind_value(x, "--xpub") for x in args.xpub or ()]
    paths = dict(_kind_value(p, "--path") for p in args.path or ())
    unknown = set(paths) - {kind for kind, _ in xpubs}
    if unknown:
        raise DescriptorError("desc_path_alone", kind=sorted(unknown)[0])
    return tuple(
        Account(
            kind, xpub, paths.get(kind) or account_path(args.wallet, kind, args.network)
        )
        for kind, xpub in xpubs
    )


def _progress_printer(lang: str) -> Callable[[Progress], None] | None:
    """Progress of a compact filter sync on standard error, at most one line
    per 10 %, when it is a terminal."""
    if not sys.stderr.isatty():
        return None
    last: dict[int, int] = {}

    def show(p: Progress) -> None:
        step = int(p.percent // 10)
        if last.get(p.descriptor) == step:
            return
        last[p.descriptor] = step
        text = message(
            "cbf_progress",
            lang,
            n=p.descriptor + 1,
            total=p.descriptors,
            percent=p.percent,
            height=p.height,
        )
        print(text, file=sys.stderr)

    return show


def add_net(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc net``."""
    nt = sub.add_parser(
        "net", parents=[common], help="show or change how the chain is reached"
    )
    nt.add_argument("dir", type=Path)
    nt.add_argument("--proxy", metavar="auto|none|IP:PORT")
    nt.add_argument(
        "--peer",
        action="append",
        metavar="IP[:PORT]",
        help="compact filters: replace the nodes (repeat for several)",
    )
    nt.add_argument(
        "--no-peers", action="store_true", help="compact filters: the DNS seeds"
    )
    clear = nt.add_mutually_exclusive_group()
    clear.add_argument("--allow-clearnet", action="store_true")
    clear.add_argument("--deny-clearnet", action="store_true")
    nt.set_defaults(handler=_cmd_net)


def _cmd_net(args: argparse.Namespace, out: TextIO) -> int:
    """``tgc net``: the proxy, the nodes and the clearnet permission."""
    if args.peer and args.no_peers:
        raise CliError(message("cli_net_peers", args.lang))
    with _store(args) as store:
        config = datadir.config_of(store)
        changed = replace(config)
        if args.proxy is not None:
            changed = replace(changed, proxy=net.parse_proxy(args.proxy))
        if args.peer or args.no_peers:
            if config.source is not SourceKind.CBF:
                raise ChainError("cbf_with_electrum")
            changed = replace(changed, peers=tuple(args.peer or ()))
        if args.allow_clearnet or args.deny_clearnet:
            if config.source is not SourceKind.ELECTRUM:
                raise ChainError("net_clearnet_electrum_only")
            changed = replace(changed, clearnet=bool(args.allow_clearnet))
        if changed != config:
            save_config(store, changed)
    shown = {
        "source": changed.source.value,
        "proxy": changed.proxy,
        "electrum": changed.electrum,
        "peers": list(changed.peers),
        "clearnet": changed.clearnet,
    }
    if args.json:
        _print_json(shown, out)
        return EXIT_OK
    lang = args.lang
    if changed.source is SourceKind.CBF:
        peers = ", ".join(changed.peers) or message("cli_net_no_peers", lang)
        text = message("cli_net_cbf", lang, **{**shown, "peers": peers})
    else:
        clearnet = "yes" if changed.clearnet else "no"
        text = message(
            "cli_net_electrum",
            lang,
            **{**shown, "clearnet": message(f"cli_net_clearnet_{clearnet}", lang)},
        )
    print(text, file=out)
    return EXIT_OK


def add_sync(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc sync``."""
    sy = sub.add_parser("sync", parents=[common], help="read the chain")
    sy.add_argument("dir", type=Path)
    sy.set_defaults(handler=_cmd_sync)


def _cmd_sync(args: argparse.Namespace, out: TextIO) -> int:
    with _store(args) as store:
        config = load_config(store)
        report = sync(store, _progress_printer(args.lang))
        wf = store.load()
        suggested = sorted(datadir.suggestions(store, args.lang))
    wallet = wf.wallet
    unlabelled = datadir.unlabelled(wallet)
    if args.json:
        _print_json(
            {
                "tip_height": report.tip_height,
                "source": None if config is None else config.source.value,
                "route": None if report.route is None else report.route.value,
                "transactions": len(wallet.transactions),
                "unspent": len(wallet.unspent()),
                "new_candidates": list(report.new_candidates),
                "warnings": [_sync_warning_json(w) for w in report.converted.warnings],
                "unlabelled": unlabelled,
                "suggested": suggested,
            },
            out,
        )
        return EXIT_OK
    lang = args.lang
    print(
        message(
            "cli_synced",
            lang,
            tip=report.tip_height,
            txs=len(wallet.transactions),
            unspent=len(wallet.unspent()),
        ),
        file=out,
    )
    if config is not None and config.source is SourceKind.CBF:
        print(f"- {message('cbf_unconfirmed', lang)}", file=out)
    if config is not None:
        key = net.warning_key(report.route, config.source is SourceKind.ELECTRUM)
        if key is not None:
            print(f"- {message(key, lang)}", file=out)
    for w in report.converted.warnings:
        print(f"- {sync_warning_text(w, lang)}", file=out)
    for line in _sync_cut_lines(wf, args.dir, lang):
        print(line, file=out)
    if unlabelled:
        print(f"- {message('cli_unlabelled', lang, n=len(unlabelled))}", file=out)
        if suggested:
            hint = message("cli_suggestions_hint", lang, n=len(suggested), dir=args.dir)
            print(f"  {hint}", file=out)
    return EXIT_OK


def _sync_cut_lines(wf: WalletFile, directory: Path, lang: str) -> list[str]:
    """After a sync: what each roundtrip that came back means, the reminder of the
    open ones, and the planned payment if it no longer fits."""
    wallet = wf.wallet
    lines = []
    for st in cut_statuses(wallet).values():
        texts = quality_text(st, wallet.settings, lang) if st.returning else []
        if st.state is CutState.OPEN or (st.returning and not texts):
            texts = [message("cut_hot_wallet", lang, cut=st.cut.id)]
        lines += [message("cli_sync_cut", lang, id=st.cut.id, text=t) for t in texts]
    planned = wallet.settings.planned_payment
    if planned:
        profile = wf.active
        feerate = wallet.settings.long_term_feerate or DEFAULT_LONG_TERM_FEERATE
        best = offered_max(max_spend(wallet, profile, feerate, None), wallet, profile)
        if best < planned:
            serious = cut_offer(wallet.settings, profile.base) is CutOffer.SERIOUS
            what = message(
                "cli_planned_without_serious"
                if serious
                else "cli_planned_without_block",
                lang,
            )
            plan = plan_cut(wallet, profile, planned, feerate)
            amount = fmt_number(planned, lang)
            if plan is None:
                text = message(
                    "cli_sync_planned_no_cut", lang, planned=amount, what=what
                )
            else:
                text = message(
                    "cli_sync_planned",
                    lang,
                    planned=amount,
                    what=what,
                    best=fmt_number(best, lang),
                    cost=fmt_number(plan.cost, lang),
                    dir=directory,
                    # As the command reads them, without separators.
                    sats=planned,
                    feerate=f"{feerate:g}",
                )
            lines.append(text)
    return lines


def add_passwd(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc passwd``."""
    pw = sub.add_parser("passwd", parents=[common], help="change the password")
    pw.add_argument("dir", type=Path)
    pw.set_defaults(handler=_cmd_passwd)


def _cmd_passwd(args: argparse.Namespace, out: TextIO) -> int:
    lang = args.lang
    if datadir.is_plain(args.dir):
        raise CliError(message("cli_passwd_plain", lang, path=args.dir))
    with _store(args) as store:
        store.change_password(_new_password(args, args.dir))
    if args.json:
        _print_json({"path": str(args.dir), "changed": True}, out)
    else:
        print(message("cli_password_changed", lang), file=out)
    return EXIT_OK


def add_encrypt(sub: Any, common: argparse.ArgumentParser) -> None:
    """``tgc encrypt``."""
    enc = sub.add_parser(
        "encrypt", parents=[common], help="encrypt a data directory of v0.2 to v0.6"
    )
    enc.add_argument("dir", type=Path)
    enc.add_argument(
        "--yes", action="store_true", help="delete the plain files without asking"
    )
    enc.set_defaults(handler=_cmd_encrypt)


def _cmd_encrypt(args: argparse.Namespace, out: TextIO) -> int:
    """Encrypt a data directory of v0.2 to v0.6: an encrypted copy, checked,
    and only after the user agrees the plain files go."""
    lang = args.lang
    path: Path = args.dir
    plain = datadir.is_plain(path)
    if not plain and not datadir.plain_files(path):
        if datadir.has_store(path):
            raise CliError(message("cli_already_encrypted", lang, path=path))
        raise CliError(message("cli_not_initialized", lang, path=path))
    password = _new_password(args, path) if plain else _password(args, path)
    if not plain:
        datadir.open_store(path, password, check_config=False).close()
    files = datadir.encrypt(path, password)
    names = ", ".join(f.name for f in files)
    print(message("cli_encrypt_checked", lang, files=names), file=sys.stderr)
    agreed = True if args.yes else _confirm(message("cli_encrypt_confirm", lang))
    if agreed is None:
        datadir.discard_encrypt(path)
        raise CliError(message("cli_encrypt_no_tty", lang))
    if not agreed:
        datadir.discard_encrypt(path)
        if args.json:
            _print_json({"path": str(path), "encrypted": False}, out)
        else:
            print(message("cli_encrypt_kept", lang), file=out)
        return EXIT_OK
    datadir.finish_encrypt(path)
    if args.json:
        _print_json(
            {"path": str(path), "encrypted": True, "deleted": [f.name for f in files]},
            out,
        )
    else:
        print(message("cli_encrypted", lang, path=path), file=out)
    return EXIT_OK


def _sync_warning_json(w: SyncWarning) -> dict[str, str | int]:
    data: dict[str, str | int] = {"kind": w.kind.value, "txid": w.txid}
    if w.amount is not None:
        data["amount"] = w.amount
    return data
