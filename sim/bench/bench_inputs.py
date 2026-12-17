"""Selector and maximum with several input limits. Reads the wallets of
gen_wallets.py and
writes one CSV row per wallet, profile, limit and amount, with the time and
the quality of each answer.

Usage: bench_inputs.py WALLETS.pkl OUT.csv CAPS [NAMES]

CAPS is a comma list; ``p`` stands for the profile's own limit. NAMES, a
comma list of wallet names, limits the run. The three amounts are 5, 15 and
30 % of the wallet, the same for every limit and code version.

Each call runs under a time alarm and the process under a memory limit, so
a search that blows up shows as a timeout instead of eating the machine."""

from __future__ import annotations

import csv
import pickle
import resource
import signal
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from thegreycow.core.privacy.params import ECONOMY, STANDARD, STRICT
from thegreycow.core.select import SpendRequest, select_coins
from thegreycow.core.select.maxspend import MaxResult, max_spend

TIMEOUT = 120
SHARES = (0.05, 0.15, 0.30)
resource.setrlimit(resource.RLIMIT_AS, (8 << 30, 8 << 30))


class Late(Exception):
    pass


def _alarm(*_: object) -> None:
    raise Late


signal.signal(signal.SIGALRM, _alarm)


def timed[T](fn: Callable[..., T], *args: object) -> tuple[T | None, float]:
    signal.alarm(TIMEOUT)
    start = time.monotonic()
    try:
        return fn(*args), time.monotonic() - start
    except Late:
        return None, float("inf")
    finally:
        signal.alarm(0)


def amount(result: MaxResult | None) -> int:
    return result.amount if result else 0


wallets = pickle.loads(Path(sys.argv[1]).read_bytes())
caps = sys.argv[3].split(",")
names = sys.argv[4].split(",") if len(sys.argv) > 4 else list(wallets)
with open(sys.argv[2], "w", newline="") as f:
    out = csv.writer(f)
    out.writerow(
        [
            "wallet",
            "profile",
            "cap",
            "unspent",
            "kind",
            "amount",
            "seconds",
            "method",
            "evaluated",
            "proposals",
            "best_inputs",
            "best_total",
            "max_no_block",
            "max_no_serious",
            "max_no_warning",
            "max_inputs",
        ]
    )
    for name in names:
        w = wallets[name]
        outs = w.outputs()
        total = sum(outs[c][1].amount for c in w.unspent())
        for p in (STANDARD, STRICT, ECONOMY):
            for cap in caps:
                limit = p.max_inputs if cap == "p" else int(cap)
                prof = replace(p, max_inputs=limit)
                m, tm = timed(max_spend, w, prof, 2.0)
                out.writerow(
                    [
                        name,
                        p.name,
                        limit,
                        len(w.unspent()),
                        "max",
                        "",
                        round(tm, 3),
                        m.method if m else "timeout",
                        m.evaluated if m else "",
                        "",
                        "",
                        "",
                        amount(m.no_block) if m else "",
                        amount(m.no_serious) if m else "",
                        amount(m.no_warning) if m else "",
                        len(m.no_block.coins) if m and m.no_block else "",
                    ]
                )
                f.flush()
                print(
                    name,
                    p.name,
                    limit,
                    "max",
                    f"{tm:.2f}s",
                    amount(m.no_block) if m else "timeout",
                    flush=True,
                )
                for share in SHARES:
                    sats = max(1, int(total * share))
                    req = SpendRequest(amount=sats, feerate=2.0, height=w.tip_height)
                    sel, ts = timed(select_coins, w, prof, req)
                    best = sel.proposals[0] if sel and sel.proposals else None
                    out.writerow(
                        [
                            name,
                            p.name,
                            limit,
                            len(w.unspent()),
                            "sel",
                            sats,
                            round(ts, 3),
                            sel.method if sel else "timeout",
                            sel.evaluated if sel else "",
                            len(sel.proposals) if sel else "",
                            len(best.coins) if best else "",
                            round(best.total) if best else "",
                            "",
                            "",
                            "",
                            "",
                        ]
                    )
                    f.flush()
                    print(
                        name,
                        p.name,
                        limit,
                        "sel",
                        sats,
                        f"{ts:.2f}s",
                        len(sel.proposals) if sel else "timeout",
                        flush=True,
                    )
