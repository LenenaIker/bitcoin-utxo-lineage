"""Command line: ``python -m tgcsim CMD``, with CMD one of run, calibrate,
rounds, summary, footprint, adoption and video.

Run from the repository root with ``PYTHONPATH=sim``.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import replace
from pathlib import Path

from tgcsim.scenario import CENTRAL, sweep_scenarios
from tgcsim.sweep import read_rows, run_all, run_one, summarize, write_rows

RESULTS = Path("sim/results")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tgcsim", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    one = sub.add_parser("run", help="one seed of the central scenario")
    one.add_argument("--target", type=int, default=CENTRAL.target)
    one.add_argument("--seed", type=int, default=1)
    one.add_argument("--policy", choices=("wasabi", "tgc", "tgc_ws"), default="wasabi")
    one.add_argument("--weeks", type=int, default=CENTRAL.weeks)

    cal = sub.add_parser(
        "calibrate",
        help="ESORICS windows and unspent outputs for Wasabi alone",
    )
    cal.add_argument("--seeds", type=int, default=50)
    cal.add_argument("--target", type=int, default=CENTRAL.target)
    cal.add_argument(
        "--consolidate", type=float, default=CENTRAL.consolidate_probability
    )
    cal.add_argument("--jobs", type=int, default=_default_jobs())

    rounds = sub.add_parser("rounds", help="the whole sweep of delivery A")
    rounds.add_argument("--seeds", type=int, default=200)
    rounds.add_argument("--first-seed", type=int, default=1)
    rounds.add_argument("--jobs", type=int, default=_default_jobs())
    rounds.add_argument("--out", type=Path, default=RESULTS / "rounds.csv")
    rounds.add_argument(
        "--only", default="", help="comma-separated configuration names"
    )
    rounds.add_argument(
        "--policies",
        default="wasabi,tgc",
        help="comma-separated: wasabi, tgc and tgc_ws (TheGreyCow stopping at "
        "Wasabi's score)",
    )

    summ = sub.add_parser("summary", help="median and IQR of a results CSV")
    summ.add_argument("csv", type=Path)

    heads = sub.add_parser(
        "video-headlines", help="the video's figures from a video CSV"
    )
    heads.add_argument("csv", type=Path)

    curve = sub.add_parser(
        "video-curve",
        help="cost against the real anonset of what is spent, one group",
    )
    curve.add_argument("--seeds", type=int, default=200)
    curve.add_argument("--jobs", type=int, default=_default_jobs())
    curve.add_argument("--out", type=Path, default=RESULTS / "video-curve.csv")
    curve.add_argument(
        "--analyse-only", action="store_true", help="read an existing --out"
    )

    foot = sub.add_parser(
        "footprint", help="delivery B2: can an analyst tell TheGreyCow users apart"
    )
    foot.add_argument("--wallets", type=int, default=200, help="seeds per policy")
    foot.add_argument("--first-seed", type=int, default=1)
    foot.add_argument("--jobs", type=int, default=_default_jobs())
    foot.add_argument("--out", type=Path, default=RESULTS / "footprint")
    foot.add_argument("--only", default="", help="comma-separated scenario names")
    foot.add_argument(
        "--analyse-only",
        action="store_true",
        help="skip the simulation and analyse an existing --out",
    )

    adopt = sub.add_parser(
        "adoption", help="small adoption run: many wallets in shared rounds"
    )
    adopt.add_argument("--seeds", type=int, default=10)
    adopt.add_argument("--wallets", type=int, default=50)
    adopt.add_argument("--jobs", type=int, default=_default_jobs())
    adopt.add_argument("--out", type=Path, default=RESULTS / "adoption.csv")

    vid = sub.add_parser("video", help="the headline measurements")
    vid.add_argument("--seeds", type=int, default=200, help="central scenarios")
    vid.add_argument(
        "--sensitivity-seeds", type=int, default=50, help="the other scenarios"
    )
    vid.add_argument("--jobs", type=int, default=_default_jobs())
    vid.add_argument("--out", type=Path, default=RESULTS / "video.csv")
    vid.add_argument("--only", default="", help="comma-separated configuration names")
    vid.add_argument("--adoption-seeds", type=int, default=10)
    vid.add_argument("--wallets", type=int, default=50)

    args = parser.parse_args(argv)
    if args.cmd == "run":
        sc = replace(CENTRAL, target=args.target, weeks=args.weeks)
        start = time.monotonic()
        row = run_one(("run", sc, args.policy, args.seed))
        row["seconds"] = round(time.monotonic() - start, 1)
        print(json.dumps(row, indent=2))
    elif args.cmd == "calibrate":
        sc = replace(
            CENTRAL, target=args.target, consolidate_probability=args.consolidate
        )
        rows = run_all(
            [("calibrate", sc)],
            range(1, args.seeds + 1),
            args.jobs,
            RESULTS / "calibrate.csv",
            policies=("wasabi",),
        )
        line = summarize(rows)[0]
        for key in (
            "esorics_a1",
            "esorics_a365",
            "final_outputs_unspent",
            "remix_share",
        ):
            print(
                f"{key}: {line[key]:.3f} [{line[key + '_q1']:.3f}, "
                f"{line[key + '_q3']:.3f}]"
            )
        print(
            "ESORICS 2025, fig. 2 (a ojo): a1 ~ 0.10, a365 < 0.20; "
            "PoPETs 2026, tabla 3: 0.111 sin gastar y "
            "0.875 de remezcla con kruw.io"
        )
    elif args.cmd == "rounds":
        configs = sweep_scenarios()
        if args.only:
            wanted = set(args.only.split(","))
            configs = [c for c in configs if c[0] in wanted]
        seeds = range(args.first_seed, args.first_seed + args.seeds)
        print(
            f"{len(configs)} configurations x {args.policies} x {args.seeds} seeds "
            f"-> {args.out}"
        )
        policies = tuple(args.policies.split(","))
        rows = run_all(configs, seeds, args.jobs, args.out, policies=policies)
        summary = args.out.with_name(args.out.stem + "-summary.csv")
        write_rows(summarize(rows), summary)
        print(f"summary -> {summary}")
    elif args.cmd == "footprint":
        _footprint(args)
    elif args.cmd == "adoption":
        _adoption(args)
    elif args.cmd == "video":
        _video(args)
    elif args.cmd == "video-headlines":
        from tgcsim import video

        rows = read_rows(args.csv)
        heads = args.csv.with_name(args.csv.stem + "-headlines.csv")
        write_rows(video.headlines(rows), heads)
        print(f"headlines -> {heads}")
    elif args.cmd == "video-curve":
        _video_curve(args)
    elif args.cmd == "summary":
        rows = read_rows(args.csv)
        summary = args.csv.with_name(args.csv.stem + "-summary.csv")
        write_rows(summarize(rows), summary)
        print(f"summary -> {summary}")
    return 0


def _footprint(args: argparse.Namespace) -> None:
    from tgcsim import footprint, linking

    names = args.only.split(",") if args.only else list(footprint.DEFAULT_SCENARIOS)
    scenarios = {k: footprint.SCENARIOS[k] for k in names}
    cache = args.out.with_suffix(".pkl")
    if args.analyse_only:
        found = [c for c in linking.load(cache) if c.scenario in scenarios]
    else:
        print(
            f"{len(scenarios)} scenarios x 2 policies x {args.wallets} seeds -> {cache}"
        )
        seeds = range(args.first_seed, args.first_seed + args.wallets)
        found = linking.collect_all(scenarios, seeds, args.jobs, cache)
    links: list[dict[str, object]] = []
    diagnostic: list[dict[str, object]] = []
    for name in scenarios:
        subset = [c for c in found if c.scenario == name]
        if not subset:
            continue
        result = linking.measure_linking(subset)
        print(linking.report(name, result))
        links.extend(result.rows(name))
        spends = [r for c in subset for r in c.spends]
        diag = footprint.analyse(spends)
        print("  diagnostic: " + footprint.report(name, diag).replace("\n", "\n  "))
        diagnostic.extend(diag.rows(name))
        args.out.with_name(f"{args.out.stem}-{name}-features.json").write_text(
            json.dumps(
                {"auc": diag.feature_auc, "importance": diag.importance}, indent=2
            ),
            encoding="utf-8",
        )
    if links:
        write_rows(links, args.out.with_name(args.out.stem + "-linking.csv"))
        write_rows(diagnostic, args.out.with_name(args.out.stem + "-diagnostic.csv"))
        print(f"results -> {args.out.parent}")


def _adoption(args: argparse.Namespace) -> None:
    from concurrent.futures import ProcessPoolExecutor

    from tgcsim import adoption

    jobs = [
        (level, seed, args.wallets)
        for level in adoption.ADOPTION
        for seed in range(1, args.seeds + 1)
    ]
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(adoption.sweep_job, jobs, chunksize=1))
    keys = list(dict.fromkeys(k for row in rows for k in row))
    write_rows([{k: row.get(k, "") for k in keys} for row in rows], args.out)
    print(f"results -> {args.out}")


def _video_curve(args: argparse.Namespace) -> None:
    from tgcsim import video

    if args.analyse_only:
        rows = read_rows(args.out)
    else:
        configs = video.curve_configs()
        print(
            f"{len(configs)} targets x {len(video.CURVE_POLICIES)} policies x "
            f"{args.seeds} seeds -> {args.out}"
        )
        rows = run_all(
            configs,
            range(1, args.seeds + 1),
            args.jobs,
            args.out,
            policies=video.CURVE_POLICIES,
            runner=video.run_one,
        )
    points = args.out.with_name(args.out.stem + "-points.csv")
    write_rows(video.curves(rows), points)
    print(f"curves -> {points}")
    equal = args.out.with_name(args.out.stem + "-equal.csv")
    write_rows(video.equal_privacy(rows), equal)
    print(f"equal privacy -> {equal}")


def _video(args: argparse.Namespace) -> None:
    from concurrent.futures import ProcessPoolExecutor

    from tgcsim import adoption, video

    configs = video.configs()
    if args.only:
        wanted = set(args.only.split(","))
        configs = [c for c in configs if c[0] in wanted]
    central = [c for c in configs if c[0].endswith(("-groups", "-one-group"))]
    others = [c for c in configs if c not in central]
    rows = []
    for part, seeds, suffix in (
        (central, args.seeds, ""),
        (others, args.sensitivity_seeds, "-sensitivity"),
    ):
        if not part or not seeds:
            continue
        out = args.out.with_name(args.out.stem + suffix + ".csv")
        print(
            f"{len(part)} configurations x {len(video.POLICIES)} policies x "
            f"{seeds} seeds -> {out}"
        )
        rows += run_all(
            part,
            range(1, seeds + 1),
            args.jobs,
            out,
            policies=video.POLICIES,
            runner=video.run_one,
        )
    if rows:
        summary = args.out.with_name(args.out.stem + "-summary.csv")
        write_rows(video.summarize(rows), summary)
        print(f"summary -> {summary}")
        heads = args.out.with_name(args.out.stem + "-headlines.csv")
        write_rows(video.headlines(rows), heads)
        print(f"headlines -> {heads}")
    if args.adoption_seeds:
        jobs = [
            (level, seed, args.wallets, "tgc_ws_cut")
            for level in adoption.ADOPTION
            for seed in range(1, args.adoption_seeds + 1)
        ]
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            found = list(pool.map(adoption.sweep_job, jobs, chunksize=1))
        keys = list(dict.fromkeys(k for row in found for k in row))
        out = args.out.with_name(args.out.stem + "-adoption.csv")
        write_rows([{k: row.get(k, "") for k in keys} for row in found], out)
        print(f"adoption -> {out}")


def _default_jobs() -> int:
    return max(1, (os.cpu_count() or 2) - 2)


if __name__ == "__main__":
    raise SystemExit(main())
