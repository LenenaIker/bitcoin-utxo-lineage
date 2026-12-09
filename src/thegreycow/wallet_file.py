"""Read and validate wallet files (YAML).

The same format describes test fixtures and, in v0.1, the wallet the CLI works
on. Transactions must appear in order: an input can only spend an output of an
earlier transaction, which also guarantees the ancestry graph is acyclic.

Example::

    founders:
      - {id: K1, class: KYC, provider: Kraken}
    transactions:
      - id: d1
        type: receive
        outputs: [{id: u1, amount: 200500, own: true, founder: K1}]
      - id: pj
        type: payjoin           # own and foreign inputs, not a coinjoin
        inputs: [u0]
        incoming: {amount: 499000, founder: K1}   # only when received
        outputs: [{id: pj:0, amount: 1499000}]
      - id: cj1
        type: coinjoin
        height: 100
        k: {100000: 100}
        k_pair: {100000: 10}
        foreign_inputs: 95
        inputs: [u1]
        outputs:
          - {id: m1, amount: 100000, own: true}
    settings:
      groups: {P2P-trace: 2}
      remix_fee_per_round: 300
      long_term_feerate: 10   # sat/vB, cost of spending the change later
      cut_min_wait_blocks: 1008     # a cut that comes back sooner is weak
      cut_amount_tolerance: 0.05    # ... or with an amount this close
      cut_min_amount: 50000         # smallest coin the planner cuts
      cut_fees: {monero: {rate: 0.02, fixed: 0}}
      planned_payment: 2000000      # warn when it no longer fits
    profiles:
      custom: {base: standard, r1_permissive: true}
    profile: {base: economy, a_min: 10}   # the active profile
    app: {wasabi_port: 37130, coordinator: kruw}
    cuts:                  # trail cuts
      - {id: c1, kind: fedimint, sent: [m1], returns: [r1]}
    revealed:              # revealed coins
      leak-2025: [u1]      # name: coins revealed directly
    labels: labels.jsonl   # BIP-329, relative to this file
    tip_height: 250          # optional: default height for R9

An output may give its ``vout`` (position in the real transaction); without
it, the position in ``outputs`` is used.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml

from thegreycow.bip329 import (
    LabelFile,
    LabelFileError,
    LabelWarning,
    apply_labels,
    load_labels,
)
from thegreycow.core import (
    BUILTIN_PROFILES,
    DEFAULT_PROFILE,
    CooldownSeverity,
    Cut,
    CutFee,
    CutKind,
    CutOffer,
    Founder,
    FounderClass,
    Group,
    Incoming,
    Output,
    Profile,
    RoundInfo,
    Settings,
    Tx,
    TxType,
    Wallet,
    WalletError,
    adjust,
    check_wallet,
    custom_profile,
    profile_changes,
)
from thegreycow.files import write_private
from thegreycow.wasabi_rpc import DEFAULT_PORT


class WalletFileError(ValueError):
    """The wallet file is malformed or inconsistent."""


PORT_RANGE = (1, 65_535)


@dataclass(frozen=True)
class AppSettings:
    """Settings of the app that are not the model's: kept with the wallet."""

    wasabi_port: int = DEFAULT_PORT
    """Port of Wasabi's JSON-RPC in the exclusion calls."""
    coordinator: str | None = None
    """Coordinator filled in when confirming a coinjoin; None: the one of
    most confirmed candidates."""


@dataclass(frozen=True)
class WalletFile:
    wallet: Wallet
    profiles: Mapping[str, Profile]
    labels: LabelFile | None = None
    """BIP-329 records the wallet file points to, kept for re-export."""
    label_warnings: tuple[LabelWarning, ...] = ()
    labels_path: Path | None = None
    active: Profile = BUILTIN_PROFILES[DEFAULT_PROFILE]
    """The profile the wallet uses unless told otherwise: a built-in one
    plus the user's changes, named after its base."""
    app: AppSettings = AppSettings()


def load(path: str | Path) -> WalletFile:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return parse(data, base_dir=Path(path).parent)


def parse(data: Any, base_dir: Path | None = None) -> WalletFile:
    """``base_dir`` resolves a relative ``labels`` path (default: cwd)."""
    root = _mapping(data, "wallet file")
    founders = _parse_founders(root.get("founders", []))
    transactions = tuple(
        _parse_tx(item, i)
        for i, item in enumerate(_list(root.get("transactions", []), "transactions"))
    )
    settings = _parse_settings(root.get("settings", {}))
    tip = root.get("tip_height")
    if tip is not None and not _is_count(tip):
        raise WalletFileError("tip_height must be a non-negative integer")
    wallet = Wallet(
        founders=founders,
        transactions=transactions,
        settings=settings,
        tip_height=tip,
        cuts=_parse_cuts(root.get("cuts", [])),
        revealed=_parse_revealed(root.get("revealed", {})),
    )
    validate(wallet)
    profiles = parse_profiles(root.get("profiles", {}))
    active = parse_active(root.get("profile"))
    app = parse_app(root.get("app"))
    if root.get("labels") is None:
        return WalletFile(wallet=wallet, profiles=profiles, active=active, app=app)
    labels_path = Path(_as_str(root["labels"], "labels"))
    if not labels_path.is_absolute():
        labels_path = (base_dir or Path.cwd()) / labels_path
    try:
        labels = load_labels(labels_path)
    except OSError as exc:
        raise WalletFileError(
            f"labels: cannot read {labels_path}: {exc.strerror}"
        ) from None
    except LabelFileError as exc:
        raise WalletFileError(f"labels {labels_path}: {exc}") from None
    applied = apply_labels(wallet, labels)
    return WalletFile(
        wallet=applied.wallet,
        profiles=profiles,
        labels=labels,
        label_warnings=applied.warnings,
        labels_path=labels_path,
        active=active,
        app=app,
    )


# Writing


def dump_data(wf: WalletFile) -> dict[str, Any]:
    """The wallet file as plain data, ready for YAML; ``parse`` reads it back
    to the same wallet and profiles. Founders are written out, so a label
    file the wallet came with is no longer needed."""
    wallet = wf.wallet
    data: dict[str, Any] = {
        "founders": [_founder_data(f) for f in wallet.founders.values()],
        "transactions": [_tx_data(tx) for tx in wallet.transactions],
    }
    settings = _settings_data(wallet.settings)
    if settings:
        data["settings"] = settings
    profiles = {
        name: _profile_data(prof)
        for name, prof in wf.profiles.items()
        if name not in BUILTIN_PROFILES
    }
    if profiles:
        data["profiles"] = profiles
    if wf.active != BUILTIN_PROFILES[DEFAULT_PROFILE]:
        data["profile"] = active_data(wf.active)
    app = app_data(wf.app)
    if app:
        data["app"] = app
    if wallet.cuts:
        data["cuts"] = [_cut_data(c) for c in wallet.cuts]
    if wallet.revealed:
        data["revealed"] = {
            name: sorted(coins) for name, coins in sorted(wallet.revealed.items())
        }
    if wallet.tip_height is not None:
        data["tip_height"] = wallet.tip_height
    return data


def dumps(wf: WalletFile) -> str:
    return yaml.safe_dump(dump_data(wf), sort_keys=False, allow_unicode=True)


def save(wf: WalletFile, path: str | Path) -> None:
    write_private(path, dumps(wf))


def _cut_data(cut: Cut) -> dict[str, Any]:
    data: dict[str, Any] = {"id": cut.id, "kind": cut.kind.value}
    for key in ("sent", "returns", "addresses"):
        value = getattr(cut, key)
        if value:
            data[key] = list(value)
    return data


def _founder_data(f: Founder) -> dict[str, Any]:
    data: dict[str, Any] = {"id": f.id, "class": f.cls.value}
    for key in ("provider", "method", "note"):
        value = getattr(f, key)
        if value is not None:
            data[key] = value
    return data


def _tx_data(tx: Tx) -> dict[str, Any]:
    data: dict[str, Any] = {"id": tx.id, "type": tx.type.value}
    if tx.height is not None:
        data["height"] = tx.height
    if tx.round is not None:
        r = tx.round
        data["k"] = dict(r.k)
        if r.k_pair:
            data["k_pair"] = dict(r.k_pair)
        data["foreign_inputs"] = r.foreign_inputs
        if r.coordinator is not None:
            data["coordinator"] = r.coordinator
        if r.foreign_from:
            data["foreign_from"] = {s: dict(c) for s, c in r.foreign_from.items()}
    if tx.inputs:
        data["inputs"] = list(tx.inputs)
    if tx.incoming is not None:
        data["incoming"] = {"amount": tx.incoming.amount}
        if tx.incoming.founder is not None:
            data["incoming"]["founder"] = tx.incoming.founder
    data["outputs"] = [_output_data(o) for o in tx.outputs]
    return data


def _output_data(o: Output) -> dict[str, Any]:
    data: dict[str, Any] = {"id": o.id, "amount": o.amount}
    if not o.own:
        data["own"] = False
    for key in ("founder", "address", "vout"):
        value = getattr(o, key)
        if value is not None:
            data[key] = value
    return data


def _settings_data(s: Settings) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if s.group_overrides:
        data["groups"] = {c.value: g.value for c, g in s.group_overrides.items()}
    if s.remix_fee_per_round is not None:
        data["remix_fee_per_round"] = s.remix_fee_per_round
    if s.long_term_feerate is not None:
        data["long_term_feerate"] = s.long_term_feerate
    for key in (
        "cut_min_wait_blocks",
        "cut_amount_tolerance",
        "cut_min_amount",
        "planned_payment",
    ):
        value = getattr(s, key)
        if value is not None:
            data[key] = value
    if s.cut_offer is not None:
        data["cut_offer"] = s.cut_offer.value
    if s.cut_fees:
        data["cut_fees"] = {
            k.value: {"rate": f.rate, "fixed": f.fixed} for k, f in s.cut_fees.items()
        }
    return data


def app_data(app: AppSettings) -> dict[str, Any]:
    """The ``app`` key: only what differs from the defaults."""
    data: dict[str, Any] = {}
    if app.wasabi_port != DEFAULT_PORT:
        data["wasabi_port"] = app.wasabi_port
    if app.coordinator is not None:
        data["coordinator"] = app.coordinator
    return data


def active_data(prof: Profile) -> dict[str, Any] | str:
    """The active profile as written: the base name alone if nothing
    changed, else the base plus the changes."""
    data = _profile_data(prof)
    return prof.base if len(data) == 1 else data


def _profile_data(prof: Profile) -> dict[str, Any]:
    """The built-in base plus the changes that rebuild ``prof``."""
    data: dict[str, Any] = {"base": prof.base}
    for key, value in profile_changes(prof).items():
        data[key] = value.value if isinstance(value, StrEnum) else value
    return data


# Parsing


def _parse_founders(raw: Any) -> dict[str, Founder]:
    founders: dict[str, Founder] = {}
    for item in _list(raw, "founders"):
        entry = _mapping(item, "founder")
        fid = _str(entry, "id", "founder")
        if fid in founders:
            raise WalletFileError(f"duplicate founder id: {fid}")
        founders[fid] = Founder(
            id=fid,
            cls=_enum(FounderClass, entry.get("class"), f"class of founder {fid}"),
            provider=_opt_str(entry, "provider", fid),
            method=_opt_str(entry, "method", fid),
            note=_opt_str(entry, "note", fid),
        )
    return founders


def _parse_tx(raw: Any, index: int) -> Tx:
    entry = _mapping(raw, f"transaction #{index}")
    tid = _str(entry, "id", f"transaction #{index}")
    ttype = _enum(TxType, entry.get("type"), f"type of transaction {tid}")
    inputs = tuple(
        _as_str(x, f"input of {tid}")
        for x in _list(entry.get("inputs", []), f"inputs of {tid}")
    )
    outputs = tuple(
        _parse_output(x, tid)
        for x in _list(entry.get("outputs", []), f"outputs of {tid}")
    )
    height = entry.get("height")
    if height is not None and (not isinstance(height, int) or height < 0):
        raise WalletFileError(f"{tid}: height must be a non-negative integer")

    round_keys = {"k", "k_pair", "foreign_inputs", "coordinator", "foreign_from"}
    round_info: RoundInfo | None = None
    if ttype is TxType.COINJOIN:
        if "k" not in entry or "foreign_inputs" not in entry:
            raise WalletFileError(f"{tid}: a coinjoin needs k and foreign_inputs")
        foreign = entry["foreign_inputs"]
        if not isinstance(foreign, int) or foreign < 1:
            raise WalletFileError(f"{tid}: foreign_inputs must be a positive integer")
        round_info = RoundInfo(
            k=_count_map(entry["k"], f"k of {tid}"),
            k_pair=_count_map(entry.get("k_pair", {}), f"k_pair of {tid}"),
            foreign_inputs=foreign,
            coordinator=_opt_str(entry, "coordinator", tid),
            foreign_from={
                _as_str(src, f"foreign_from of {tid}"): _count_map(
                    counts, f"foreign_from.{src} of {tid}"
                )
                for src, counts in _mapping(
                    entry.get("foreign_from", {}), f"foreign_from of {tid}"
                ).items()
            },
        )
    elif round_keys & entry.keys():
        raise WalletFileError(f"{tid}: round fields are only allowed on coinjoins")

    incoming: Incoming | None = None
    if "incoming" in entry:
        if ttype is not TxType.PAYJOIN:
            raise WalletFileError(f"{tid}: incoming is only allowed on a payjoin")
        raw_in = _mapping(entry["incoming"], f"incoming of {tid}")
        unknown = sorted(set(raw_in) - {"amount", "founder"})
        if unknown:
            raise WalletFileError(f"{tid}: incoming has an unknown key {unknown[0]}")
        amount = raw_in.get("amount")
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            raise WalletFileError(
                f"{tid}: incoming.amount must be a positive integer (sats)"
            )
        incoming = Incoming(amount, _opt_str(raw_in, "founder", f"incoming of {tid}"))

    return Tx(
        id=tid,
        type=ttype,
        inputs=inputs,
        outputs=outputs,
        height=height,
        round=round_info,
        incoming=incoming,
    )


def _parse_output(raw: Any, tid: str) -> Output:
    entry = _mapping(raw, f"output of {tid}")
    oid = _str(entry, "id", f"output of {tid}")
    amount = entry.get("amount")
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise WalletFileError(f"{oid}: amount must be a positive integer (sats)")
    own = entry.get("own", True)
    if not isinstance(own, bool):
        raise WalletFileError(f"{oid}: own must be true or false")
    vout = entry.get("vout")
    if vout is not None and not _is_count(vout):
        raise WalletFileError(f"{oid}: vout must be a non-negative integer")
    return Output(
        id=oid,
        amount=amount,
        own=own,
        founder=_opt_str(entry, "founder", oid),
        address=_opt_str(entry, "address", oid),
        vout=vout,
    )


def _parse_settings(raw: Any) -> Settings:
    entry = _mapping(raw, "settings")
    overrides: dict[FounderClass, Group] = {}
    for cls, group in _mapping(entry.get("groups", {}), "settings.groups").items():
        overrides[_enum(FounderClass, cls, "class in settings.groups")] = _enum(
            Group, group, f"group of {cls} in settings.groups"
        )
    fee = entry.get("remix_fee_per_round")
    if fee is not None and (not isinstance(fee, int) or fee < 0):
        raise WalletFileError(
            "settings.remix_fee_per_round must be a non-negative integer"
        )
    ltf = entry.get("long_term_feerate")
    if ltf is not None and (
        isinstance(ltf, bool) or not isinstance(ltf, (int, float)) or ltf < 0
    ):
        raise WalletFileError(
            "settings.long_term_feerate must be a non-negative number"
        )
    wait = _opt_count(entry, "cut_min_wait_blocks")
    min_amount = _opt_count(entry, "cut_min_amount")
    planned = _opt_count(entry, "planned_payment")
    tol = entry.get("cut_amount_tolerance")
    if tol is not None and (
        isinstance(tol, bool) or not isinstance(tol, (int, float)) or not 0 <= tol < 1
    ):
        raise WalletFileError("settings.cut_amount_tolerance must be in [0, 1)")
    cut_fees: dict[CutKind, CutFee] = {}
    for kind, spec in _mapping(entry.get("cut_fees", {}), "settings.cut_fees").items():
        what = f"settings.cut_fees.{kind}"
        k = _enum(CutKind, kind, what)
        raw_fee = _mapping(spec, what)
        rate = raw_fee.get("rate", 0)
        fixed = raw_fee.get("fixed", 0)
        if (
            isinstance(rate, bool)
            or not isinstance(rate, (int, float))
            or not 0 <= rate < 1
        ):
            raise WalletFileError(f"{what}.rate must be in [0, 1)")
        if not _is_count(fixed):
            raise WalletFileError(f"{what}.fixed must be a non-negative integer")
        cut_fees[k] = CutFee(float(rate), fixed)
    return Settings(
        group_overrides=overrides,
        remix_fee_per_round=fee,
        long_term_feerate=None if ltf is None else float(ltf),
        cut_min_wait_blocks=wait,
        cut_amount_tolerance=None if tol is None else float(tol),
        cut_min_amount=min_amount,
        cut_fees=cut_fees,
        cut_offer=(
            None
            if entry.get("cut_offer") is None
            else _enum(CutOffer, entry["cut_offer"], "settings.cut_offer")
        ),
        planned_payment=planned,
    )


def _opt_count(entry: Mapping[str, Any], key: str) -> int | None:
    value = entry.get(key)
    if value is not None and not _is_count(value):
        raise WalletFileError(f"settings.{key} must be a non-negative integer")
    return value


def _parse_revealed(raw: Any) -> dict[str, frozenset[str]]:
    return {
        _as_str(name, "revelation name"): frozenset(
            _as_str(c, f"coin of revelation {name}")
            for c in _list(coins, f"revelation {name}")
        )
        for name, coins in _mapping(raw, "revealed").items()
    }


def _parse_cuts(raw: Any) -> tuple[Cut, ...]:
    cuts = []
    for item in _list(raw, "cuts"):
        entry = _mapping(item, "cut")
        cid = _str(entry, "id", "cut")
        unknown = sorted(
            set(entry) - {"id", "kind", "sent", "returns", "addresses"}, key=str
        )
        if unknown:
            raise WalletFileError(f"cut {cid}: unknown key {unknown[0]}")
        kind = _enum(CutKind, entry.get("kind", "other"), f"kind of cut {cid}")
        lists = {
            key: tuple(
                _as_str(v, f"{key} of cut {cid}")
                for v in _list(entry.get(key, []), f"{key} of cut {cid}")
            )
            for key in ("sent", "returns", "addresses")
        }
        cuts.append(Cut(cid, kind, lists["sent"], lists["returns"], lists["addresses"]))
    return tuple(cuts)


def parse_profiles(raw: Any) -> dict[str, Profile]:
    profiles = dict(BUILTIN_PROFILES)
    for name, spec in _mapping(raw, "profiles").items():
        if name in BUILTIN_PROFILES:
            raise WalletFileError(f"profile {name} is builtin and cannot be redefined")
        params = dict(_mapping(spec, f"profile {name}"))
        base_name = params.pop("base", "standard")
        if base_name not in BUILTIN_PROFILES:
            raise WalletFileError(f"profile {name}: unknown base {base_name}")
        try:
            profiles[name] = custom_profile(
                name, BUILTIN_PROFILES[base_name], _profile_params(params)
            )
        except (ValueError, TypeError) as exc:
            raise WalletFileError(f"profile {name}: {exc}") from exc
    return profiles


def _profile_params(params: dict[str, Any]) -> dict[str, Any]:
    """Profile changes as read from YAML or JSON, with enums restored."""
    if "cooldown_severity" in params:
        params["cooldown_severity"] = CooldownSeverity(params["cooldown_severity"])
    return params


def parse_active(raw: Any) -> Profile:
    """The ``profile`` key: absent (the default profile), a built-in name,
    or ``{base: NAME, field: value, ...}``."""
    if raw is None:
        return BUILTIN_PROFILES[DEFAULT_PROFILE]
    if isinstance(raw, str):
        raw = {"base": raw}
    params = dict(_mapping(raw, "profile"))
    base_name = params.pop("base", DEFAULT_PROFILE)
    if base_name not in BUILTIN_PROFILES:
        raise WalletFileError(f"profile: unknown base {base_name}")
    try:
        return adjust(BUILTIN_PROFILES[base_name], _profile_params(params))
    except (ValueError, TypeError) as exc:
        raise WalletFileError(f"profile: {exc}") from exc


def parse_app(raw: Any) -> AppSettings:
    """The ``app`` key: absent, or ``{wasabi_port: N, coordinator: NAME}``."""
    if raw is None:
        return AppSettings()
    entry = _mapping(raw, "app")
    unknown = sorted(set(entry) - {"wasabi_port", "coordinator"})
    if unknown:
        raise WalletFileError(f"app: unknown key {unknown[0]}")
    port = entry.get("wasabi_port", DEFAULT_PORT)
    low, high = PORT_RANGE
    if not _is_count(port) or not low <= port <= high:
        raise WalletFileError(f"app.wasabi_port must be an integer in [{low}, {high}]")
    coordinator = entry.get("coordinator")
    if coordinator is not None:
        coordinator = _as_str(coordinator, "app.coordinator").strip() or None
    return AppSettings(wasabi_port=port, coordinator=coordinator)


# Consistency checks


def validate(wallet: Wallet, *, check_amounts: bool = True) -> None:
    """Raise ``WalletFileError`` if the wallet is inconsistent (see
    ``consistency.check_wallet``, which holds the checks)."""
    try:
        check_wallet(wallet, check_amounts=check_amounts)
    except WalletError as exc:
        raise WalletFileError(str(exc)) from exc


# Small typed accessors over untyped YAML data


def _is_count(value: Any) -> bool:
    """A non-negative integer (YAML booleans are ints in Python)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _mapping(value: Any, what: str) -> Mapping[Any, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise WalletFileError(f"{what} must be a mapping")
    return value


def _list(value: Any, what: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise WalletFileError(f"{what} must be a list")
    return value


def _as_str(value: Any, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise WalletFileError(f"{what} must be a non-empty string")
    return value


def _str(entry: Mapping[str, Any], key: str, what: str) -> str:
    if key not in entry:
        raise WalletFileError(f"{what}: missing {key}")
    return _as_str(entry[key], f"{what}.{key}")


def _opt_str(entry: Mapping[str, Any], key: str, what: str) -> str | None:
    value = entry.get(key)
    return None if value is None else _as_str(value, f"{what}.{key}")


def _enum[E: (FounderClass, TxType, Group, CutKind, CutOffer)](
    cls: type[E], value: Any, what: str
) -> E:
    try:
        return cls(value)
    except ValueError:
        valid = ", ".join(str(m.value) for m in cls)
        raise WalletFileError(f"{what}: {value!r} is not one of {valid}") from None


def _count_map(value: Any, what: str) -> dict[int, int]:
    result: dict[int, int] = {}
    for key, count in _mapping(value, what).items():
        if not isinstance(key, int) or key <= 0:
            raise WalletFileError(
                f"{what}: denomination {key!r} must be a positive integer"
            )
        if not isinstance(count, int) or count < 1:
            raise WalletFileError(f"{what}: count for {key} must be a positive integer")
        result[key] = count
    return result
