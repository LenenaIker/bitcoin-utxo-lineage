"""Output the commands share: JSON and the readable lines of reports,
proposals, genomes and maximums."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, TextIO

from thegreycow.core import (
    CutPlan,
    Finding,
    Genome,
    MaxResult,
    Profile,
    Proposal,
    Report,
    genome_lines,
    message,
    proposal_lines,
    report_lines,
)
from thegreycow.wallet_file import WalletFile


def _cut_plan_json(plan: CutPlan | None) -> dict[str, Any] | None:
    if plan is None:
        return None
    return {
        "kind": plan.kind.value,
        "group": int(plan.group),
        "coins": list(plan.coins),
        "legs": [
            {
                "coin": leg.coin,
                "amount": leg.amount,
                "mining": leg.mining,
                "service": leg.service,
                "back": leg.back,
            }
            for leg in plan.legs
        ],
        "sent": plan.sent,
        "cost": plan.cost,
        "back": plan.back,
        "target": plan.target,
        "verdict": plan.verdict.name.lower(),
    }


def _max_json(r: MaxResult | None) -> dict[str, Any] | None:
    if r is None:
        return None
    return {
        "coins": list(r.coins),
        "amount": r.amount,
        "gross": r.gross,
        "fee": r.fee,
        "verdict": r.report.verdict.name.lower(),
        "rules": sorted(r.report.rules),
        "bits": r.report.bits,
        "unconfirmed": list(r.unconfirmed),
        "explanations": list(r.report.explanations),
    }


def _print_pending(
    pending: Mapping[str, Sequence[str]], path: Path, lang: str, out: TextIO
) -> None:
    for txid, coins in pending.items():
        text = message(
            "cli_pending_note", lang, txid=txid, coins=", ".join(coins), dir=path
        )
        print(text, file=out)


def _proposal_json(p: Proposal) -> dict[str, Any]:
    return {
        "coins": list(p.coins),
        "total": p.total,
        "privacy_sats": p.privacy_sats,
        "bits": p.report.bits,
        "fee": p.fees.fee,
        "change": p.fees.change,
        "change_cost": p.fees.change_cost,
        "vsize": p.fees.vsize,
        "verdict": p.report.verdict.name.lower(),
        "rules": sorted(p.report.rules),
        "explanations": list(p.report.explanations),
        "unconfirmed": list(p.unconfirmed),
    }


def _print_proposal(n: int, p: Proposal, lang: str, out: TextIO) -> None:
    for line in proposal_lines(n, p, lang):
        print(line, file=out)


def _print_report(report: Report, lang: str, out: TextIO, *, show_cost: bool) -> None:
    for line in report_lines(report, lang, show_cost=show_cost):
        print(line, file=out)


def _print_genome(
    gen: Genome, wf: WalletFile, profile: Profile, lang: str, out: TextIO
) -> None:
    for line in genome_lines(gen, wf.wallet, profile, lang):
        print(line, file=out)


def _report_json(report: Report, coins: Sequence[str], profile: Profile) -> Any:
    return {
        "coins": list(coins),
        "profile": profile.name,
        "verdict": report.verdict.name.lower(),
        "rules": sorted(report.rules),
        "bits": report.bits,
        "bits_per_observer": dict(report.bits_per_observer),
        "sats": report.sats,
        "explanations": list(report.explanations),
        "findings": [
            {
                "rule": f.rule,
                "verdict": f.verdict.name.lower(),
                "data": _finding_data_json(f),
            }
            for f in report.findings
        ],
    }


def _finding_data_json(f: Finding) -> Any:
    """The facts of a finding, as the JSON has always shown them."""
    return _jsonable(f.data.as_json())


def _jsonable(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return _jsonable(asdict(value))
    if isinstance(value, Enum):
        return value.value if not isinstance(value, int) else value.name.lower()
    if isinstance(value, Mapping):
        return {str(_jsonable(k)): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted((_jsonable(v) for v in value), key=str)
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _print_json(data: Any, out: TextIO) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2), file=out)
