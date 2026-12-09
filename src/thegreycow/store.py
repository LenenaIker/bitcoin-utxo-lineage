"""SQLite store of a TheGreyCow wallet.

A data directory holds this file (``tgc.sqlite``), encrypted with SQLCipher.
The key is PBKDF2-HMAC-SHA512
of ``tgc1:`` and the password, with SQLCipher's salt and iterations: the same
key SQLCipher derives from that passphrase, so any SQLCipher tool opens the
file with it. TheGreyCow derives it once per process and hands it over raw,
because the app opens the store for every call. An empty password still
encrypts, with a key anyone can derive: one format and one code path.

Directories made by v0.2 to v0.6 hold a plain SQLite file and one BDK
database per descriptor (``bdk-N.sqlite``); they still open, without a
password, until ``tgc encrypt`` migrates them. An encrypted store keeps BDK's
state itself (table ``bdk_changeset``).

What is stored is exactly what a wallet file describes, so ``load`` returns
the same ``WalletFile`` a YAML would: transactions in order, own and payment
outputs, rounds, founders, settings, custom profiles and the BIP-329 records
as they came. Edges are not stored: the ancestry graph rebuilds them.

Besides that, the store keeps what only TheGreyCow knows about the chain data:
the user's verdict on each coinjoin candidate, accepted warnings, and two
caches (``ancestry`` and ``anonset``) tagged with a graph version so that any
change to the chain data or the labels invalidates them.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

import sqlcipher3

from thegreycow.bip329 import LabelFile, apply_labels, parse_jsonl
from thegreycow.core import (
    AnonsetEngine,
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
    genome,
    profile_changes,
)
from thegreycow.files import make_private_dir
from thegreycow.wallet_file import (
    AppSettings,
    WalletFile,
    WalletFileError,
    active_data,
    app_data,
    parse_active,
    parse_app,
    parse_profiles,
    validate,
)

DB_NAME = "tgc.sqlite"
ACTIVE_PROFILE_KEY = "active_profile"
APP_KEY = "app"
SCHEMA_VERSION = 3
KEY_PREFIX = "tgc1:"
"""Prefix of the passphrase; a new key derivation would use ``tgc2:``."""
KDF_ITERATIONS = 256_000
"""SQLCipher 4's default for PBKDF2-HMAC-SHA512."""
SALT_SIZE = 16
_PLAIN_HEADER = b"SQLite format 3\x00"


def profile_key(profile: Profile) -> str:
    """Cache key of a profile: its base plus its changes, so two profiles
    with the same name and different values never share cached anonsets."""
    changes = {k: str(v) for k, v in profile_changes(profile).items()}
    return json.dumps([profile.base, changes], sort_keys=True)


class StoreError(RuntimeError):
    pass


class WrongPassword(StoreError):
    """The password does not open the store (or the file is damaged:
    SQLCipher cannot tell the two apart)."""


def is_plaintext(path: str | Path) -> bool:
    """A store of v0.2 to v0.6, not encrypted."""
    try:
        with open(path, "rb") as fh:
            return fh.read(len(_PLAIN_HEADER)) == _PLAIN_HEADER
    except FileNotFoundError:
        return False


@functools.lru_cache(maxsize=8)
def _derive(password: str, salt: bytes) -> bytes:
    secret = (KEY_PREFIX + password).encode()
    return hashlib.pbkdf2_hmac("sha512", secret, salt, KDF_ITERATIONS, 32)


def _salt_of(path: Path) -> bytes | None:
    """SQLCipher keeps the salt in the first 16 bytes of the file."""
    try:
        with open(path, "rb") as fh:
            salt = fh.read(SALT_SIZE)
    except FileNotFoundError:
        return None
    return salt if len(salt) == SALT_SIZE else None


def _raw_key(password: str, salt: bytes, *, with_salt: bool = True) -> str:
    key = _derive(password, salt).hex()
    return f"\"x'{key}{salt.hex() if with_salt else ''}'\""


def _connect_encrypted(path: Path, password: str) -> sqlite3.Connection:
    """Open (or create) an encrypted store. Raises ``WrongPassword``."""
    salt = _salt_of(path) or os.urandom(SALT_SIZE)
    db = sqlcipher3.connect(str(path))
    db.execute("PRAGMA cipher_log_level = NONE")
    db.execute(f"PRAGMA key = {_raw_key(password, salt)}")
    try:
        db.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlcipher3.DatabaseError:
        db.close()
        raise WrongPassword(f"{path}: wrong password or damaged file") from None
    return cast(sqlite3.Connection, db)


class CoinjoinStatus(StrEnum):
    """The user's verdict on a transaction that looks like a coinjoin."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Candidate:
    txid: str
    status: CoinjoinStatus
    coordinator: str | None = None


_SCHEMA = """
CREATE TABLE version (schema INTEGER NOT NULL);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE tx (
    txid TEXT PRIMARY KEY,
    seq INTEGER NOT NULL UNIQUE,
    type TEXT NOT NULL,
    height INTEGER
);
CREATE TABLE utxo (
    id TEXT PRIMARY KEY,
    txid TEXT NOT NULL REFERENCES tx(txid) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    vout INTEGER,
    amount INTEGER NOT NULL,
    own INTEGER NOT NULL,
    founder TEXT,
    address TEXT,
    UNIQUE (txid, position)
);
CREATE TABLE input (
    txid TEXT NOT NULL REFERENCES tx(txid) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    coin TEXT NOT NULL,
    PRIMARY KEY (txid, position)
);
CREATE TABLE ronda (
    txid TEXT PRIMARY KEY REFERENCES tx(txid) ON DELETE CASCADE,
    coordinator TEXT,
    foreign_inputs INTEGER NOT NULL
);
CREATE TABLE ronda_denominacion (
    txid TEXT NOT NULL REFERENCES ronda(txid) ON DELETE CASCADE,
    amount INTEGER NOT NULL,
    k INTEGER NOT NULL,
    k_pair INTEGER,
    PRIMARY KEY (txid, amount)
);
CREATE TABLE ronda_ajena (
    txid TEXT NOT NULL REFERENCES ronda(txid) ON DELETE CASCADE,
    source TEXT NOT NULL,
    amount INTEGER NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (txid, source, amount)
);
CREATE TABLE payjoin (
    txid TEXT PRIMARY KEY REFERENCES tx(txid) ON DELETE CASCADE,
    amount INTEGER NOT NULL,
    founder TEXT
);
CREATE TABLE coinjoin_candidato (
    txid TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    coordinator TEXT
);
CREATE TABLE fundador (
    id TEXT PRIMARY KEY,
    class TEXT NOT NULL,
    provider TEXT,
    method TEXT,
    note TEXT
);
CREATE TABLE etiqueta (
    seq INTEGER PRIMARY KEY,
    record TEXT NOT NULL
);
CREATE TABLE grupo (class TEXT PRIMARY KEY, grp INTEGER NOT NULL);
CREATE TABLE perfil (name TEXT PRIMARY KEY, params TEXT NOT NULL);
CREATE TABLE aviso (
    id INTEGER PRIMARY KEY,
    ref TEXT NOT NULL,
    rule TEXT NOT NULL,
    verdict TEXT NOT NULL,
    explanation TEXT NOT NULL,
    accepted INTEGER NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE ascendencia (
    utxo TEXT NOT NULL,
    founder TEXT NOT NULL,
    graph_version INTEGER NOT NULL,
    PRIMARY KEY (utxo, founder)
);
CREATE TABLE anonset (
    utxo TEXT NOT NULL,
    profile TEXT NOT NULL,
    observer TEXT NOT NULL,
    value REAL NOT NULL,
    blind_hops INTEGER NOT NULL,
    graph_version INTEGER NOT NULL,
    PRIMARY KEY (utxo, profile, observer)
);
CREATE TABLE bdk_changeset (
    descriptor TEXT NOT NULL,
    seq INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (descriptor, seq)
);
"""


_PAYJOIN_TABLE = """
CREATE TABLE IF NOT EXISTS payjoin (
    txid TEXT PRIMARY KEY REFERENCES tx(txid) ON DELETE CASCADE,
    amount INTEGER NOT NULL,
    founder TEXT
);
"""
"""Schema 2 (v1.0): the incoming sats of each received payjoin."""

_BDK_TABLE = """
CREATE TABLE IF NOT EXISTS bdk_changeset (
    descriptor TEXT NOT NULL,
    seq INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (descriptor, seq)
);
"""
"""Schema 3 (v1.0): BDK's state, one JSON ChangeSet per row
(``thegreycow.bdkstate``). Only an encrypted store uses it."""


class Store:
    """One open ``tgc.sqlite``. Use as a context manager or call ``close``.

    A new store is always encrypted with ``password`` (empty is allowed). A
    plain store of v0.2 to v0.6 opens without one (``encrypted`` is False).
    Raises ``WrongPassword``."""

    def __init__(self, path: str | Path, password: str = "") -> None:
        self.path = Path(path)
        self.encrypted = not is_plaintext(self.path)
        if self.encrypted:
            self._db = _connect_encrypted(self.path, password)
        else:
            self._db = sqlite3.connect(self.path)
        self._db.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    @classmethod
    def open_dir(cls, data_dir: str | Path, password: str = "") -> Store:
        directory = Path(data_dir)
        make_private_dir(directory)
        return cls(directory / DB_NAME, password)

    def change_password(self, password: str) -> None:
        """New password, same salt and file (``PRAGMA rekey``)."""
        if not self.encrypted:
            raise StoreError(f"{self.path}: not encrypted (tgc encrypt)")
        salt = _salt_of(self.path)
        assert salt is not None
        self._db.execute(f"PRAGMA rekey = {_raw_key(password, salt, with_salt=False)}")

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._db:
            yield self._db

    def _migrate(self) -> None:
        tables = {
            r[0]
            for r in self._db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "version" not in tables:
            with self._tx() as db:
                db.executescript(_SCHEMA)
                db.execute("INSERT INTO version VALUES (?)", (SCHEMA_VERSION,))
            return
        (version,) = self._db.execute("SELECT schema FROM version").fetchone()
        if version > SCHEMA_VERSION:
            raise StoreError(
                f"{self.path}: schema {version} is newer than this version of tgc"
            )
        if version < 2:
            with self._tx() as db:
                db.executescript(_PAYJOIN_TABLE)
                db.execute("UPDATE version SET schema = 2")
        if version < 3:
            with self._tx() as db:
                db.executescript(_BDK_TABLE)
                db.execute("UPDATE version SET schema = 3")

    # BDK's state (encrypted stores)

    def bdk_changesets(self, descriptor: str) -> list[str]:
        rows = self._db.execute(
            "SELECT data FROM bdk_changeset WHERE descriptor = ? ORDER BY seq",
            (descriptor,),
        )
        return [str(r[0]) for r in rows]

    def add_bdk_changeset(self, descriptor: str, data: str) -> None:
        with self._tx() as db:
            db.execute(
                "INSERT INTO bdk_changeset VALUES (?, "
                "(SELECT coalesce(max(seq), 0) + 1 FROM bdk_changeset "
                "WHERE descriptor = ?), ?)",
                (descriptor, descriptor, data),
            )

    def delete_bdk_changesets(self, descriptor: str) -> None:
        """Forget BDK's state of ``descriptor``; the next load makes it anew."""
        with self._tx() as db:
            db.execute("DELETE FROM bdk_changeset WHERE descriptor = ?", (descriptor,))

    def set_bdk_changeset(self, descriptor: str, data: str) -> None:
        """Replace every row of ``descriptor`` with one (the merged state)."""
        with self._tx() as db:
            db.execute("DELETE FROM bdk_changeset WHERE descriptor = ?", (descriptor,))
            db.execute("INSERT INTO bdk_changeset VALUES (?, 1, ?)", (descriptor, data))

    # Meta

    def get_meta(self, key: str) -> str | None:
        row = self._db.execute(
            "SELECT value FROM meta WHERE key = ?", (key,)
        ).fetchone()
        return None if row is None else str(row[0])

    def set_meta(self, key: str, value: str | None) -> None:
        with self._tx() as db:
            if value is None:
                db.execute("DELETE FROM meta WHERE key = ?", (key,))
            else:
                db.execute(
                    "INSERT INTO meta VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, value),
                )

    def get_json(self, key: str) -> Any:
        raw = self.get_meta(key)
        return None if raw is None else json.loads(raw)

    def set_json(self, key: str, value: Any) -> None:
        self.set_meta(key, None if value is None else json.dumps(value))

    @property
    def graph_version(self) -> int:
        return int(self.get_meta("graph_version") or 0)

    def _bump(self, db: sqlite3.Connection) -> None:
        db.execute(
            "INSERT INTO meta VALUES ('graph_version', '1') "
            "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1"
        )

    # Wallet

    def save_wallet(self, wallet: Wallet) -> None:
        """Replace the chain data, founders and settings with ``wallet``."""
        try:
            validate(wallet, check_amounts=False)
        except WalletFileError as exc:
            raise StoreError(f"refusing to store an invalid wallet: {exc}") from None
        with self._tx() as db:
            for table in ("tx", "fundador", "grupo"):
                db.execute(f"DELETE FROM {table}")
            for f in wallet.founders.values():
                db.execute(
                    "INSERT INTO fundador VALUES (?, ?, ?, ?, ?)",
                    (f.id, f.cls.value, f.provider, f.method, f.note),
                )
            for seq, tx in enumerate(wallet.transactions):
                self._insert_tx(db, seq, tx)
            self._write_settings(db, wallet.settings)
            self._set(db, "tip_height", wallet.tip_height)
            self._set(db, "cuts", _cuts_json(wallet))
            self._set(db, "revealed", _revealed_json(wallet))
            self._bump(db)

    def save_settings(self, settings: Settings) -> None:
        """Replace the group overrides and fees, leaving the chain alone."""
        with self._tx() as db:
            db.execute("DELETE FROM grupo")
            self._write_settings(db, settings)
            self._bump(db)

    def _write_settings(self, db: sqlite3.Connection, settings: Settings) -> None:
        for cls, group in settings.group_overrides.items():
            db.execute("INSERT INTO grupo VALUES (?, ?)", (cls.value, int(group)))
        self._set(db, "remix_fee_per_round", settings.remix_fee_per_round)
        ltf = settings.long_term_feerate
        self._set(db, "long_term_feerate", None if ltf is None else repr(ltf))
        self._set(db, "cut_settings", _cut_settings_json(settings))

    @staticmethod
    def _set(db: sqlite3.Connection, key: str, value: int | str | None) -> None:
        db.execute("DELETE FROM meta WHERE key = ?", (key,))
        if value is not None:
            db.execute("INSERT INTO meta VALUES (?, ?)", (key, str(value)))

    @staticmethod
    def _insert_tx(db: sqlite3.Connection, seq: int, tx: Tx) -> None:
        db.execute(
            "INSERT INTO tx VALUES (?, ?, ?, ?)", (tx.id, seq, tx.type.value, tx.height)
        )
        for pos, out in enumerate(tx.outputs):
            db.execute(
                "INSERT INTO utxo VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    out.id,
                    tx.id,
                    pos,
                    out.vout,
                    out.amount,
                    int(out.own),
                    out.founder,
                    out.address,
                ),
            )
        for pos, coin in enumerate(tx.inputs):
            db.execute("INSERT INTO input VALUES (?, ?, ?)", (tx.id, pos, coin))
        if tx.incoming is not None:
            db.execute(
                "INSERT INTO payjoin VALUES (?, ?, ?)",
                (tx.id, tx.incoming.amount, tx.incoming.founder),
            )
        if tx.round is None:
            return
        rnd = tx.round
        db.execute(
            "INSERT INTO ronda VALUES (?, ?, ?)",
            (tx.id, rnd.coordinator, rnd.foreign_inputs),
        )
        for amount, k in rnd.k.items():
            db.execute(
                "INSERT INTO ronda_denominacion VALUES (?, ?, ?, ?)",
                (tx.id, amount, k, rnd.k_pair.get(amount)),
            )
        for source, counts in rnd.foreign_from.items():
            for amount, n in counts.items():
                db.execute(
                    "INSERT INTO ronda_ajena VALUES (?, ?, ?, ?)",
                    (tx.id, source, amount, n),
                )

    def load_wallet(self) -> Wallet:
        """The stored wallet, before applying labels."""
        db = self._db
        founders = {
            fid: Founder(
                id=fid, cls=FounderClass(cls), provider=prov, method=meth, note=note
            )
            for fid, cls, prov, meth, note in db.execute(
                "SELECT id, class, provider, method, note FROM fundador ORDER BY id"
            )
        }
        outputs: dict[str, list[Output]] = {}
        for txid, oid, vout, amount, own, founder, address in db.execute(
            "SELECT txid, id, vout, amount, own, founder, address FROM utxo "
            "ORDER BY txid, position"
        ):
            outputs.setdefault(txid, []).append(
                Output(
                    id=oid,
                    amount=amount,
                    own=bool(own),
                    founder=founder,
                    address=address,
                    vout=vout,
                )
            )
        inputs: dict[str, list[str]] = {}
        for txid, coin in db.execute(
            "SELECT txid, coin FROM input ORDER BY txid, position"
        ):
            inputs.setdefault(txid, []).append(coin)
        rounds = self._load_rounds()
        incoming = {
            txid: Incoming(amount, founder)
            for txid, amount, founder in db.execute(
                "SELECT txid, amount, founder FROM payjoin"
            )
        }
        transactions = tuple(
            Tx(
                id=txid,
                type=TxType(ttype),
                inputs=tuple(inputs.get(txid, ())),
                outputs=tuple(outputs.get(txid, ())),
                height=height,
                round=rounds.get(txid),
                incoming=incoming.get(txid),
            )
            for txid, ttype, height in db.execute(
                "SELECT txid, type, height FROM tx ORDER BY seq"
            )
        )
        overrides = {
            FounderClass(cls): Group(grp)
            for cls, grp in db.execute("SELECT class, grp FROM grupo")
        }
        cut = json.loads(self.get_meta("cut_settings") or "{}")
        fee = self.get_meta("remix_fee_per_round")
        ltf = self.get_meta("long_term_feerate")
        tip = self.get_meta("tip_height")
        pending = frozenset(
            txid
            for (txid,) in db.execute(
                "SELECT txid FROM coinjoin_candidato WHERE status = ?",
                (CoinjoinStatus.PENDING.value,),
            )
        )
        cuts = tuple(
            Cut(
                c["id"],
                CutKind(c["kind"]),
                tuple(c["sent"]),
                tuple(c["returns"]),
                tuple(c["addresses"]),
            )
            for c in json.loads(self.get_meta("cuts") or "[]")
        )
        revealed = {
            name: frozenset(coins)
            for name, coins in json.loads(self.get_meta("revealed") or "{}").items()
        }
        return Wallet(
            founders=founders,
            transactions=transactions,
            cuts=cuts,
            revealed=revealed,
            pending_coinjoins=pending,
            settings=Settings(
                group_overrides=overrides,
                remix_fee_per_round=None if fee is None else int(fee),
                long_term_feerate=None if ltf is None else float(ltf),
                cut_min_wait_blocks=cut.get("min_wait_blocks"),
                cut_amount_tolerance=cut.get("amount_tolerance"),
                cut_min_amount=cut.get("min_amount"),
                cut_fees={
                    CutKind(k): CutFee(float(v["rate"]), int(v["fixed"]))
                    for k, v in cut.get("fees", {}).items()
                },
                planned_payment=cut.get("planned_payment"),
                cut_offer=None if "offer" not in cut else CutOffer(cut["offer"]),
            ),
            tip_height=None if tip is None else int(tip),
        )

    def _load_rounds(self) -> dict[str, RoundInfo]:
        db = self._db
        k: dict[str, dict[int, int]] = {}
        k_pair: dict[str, dict[int, int]] = {}
        for txid, amount, count, pair in db.execute(
            "SELECT txid, amount, k, k_pair FROM ronda_denominacion ORDER BY amount"
        ):
            k.setdefault(txid, {})[amount] = count
            if pair is not None:
                k_pair.setdefault(txid, {})[amount] = pair
        foreign: dict[str, dict[str, dict[int, int]]] = {}
        for txid, source, amount, n in db.execute(
            "SELECT txid, source, amount, count FROM ronda_ajena "
            "ORDER BY source, amount"
        ):
            foreign.setdefault(txid, {}).setdefault(source, {})[amount] = n
        return {
            txid: RoundInfo(
                k=k.get(txid, {}),
                foreign_inputs=fi,
                k_pair=k_pair.get(txid, {}),
                coordinator=coord,
                foreign_from=foreign.get(txid, {}),
            )
            for txid, coord, fi in db.execute(
                "SELECT txid, coordinator, foreign_inputs FROM ronda"
            )
        }

    def load(self) -> WalletFile:
        """Same result as loading the equivalent wallet file."""
        wallet = self.load_wallet()
        profiles = self.profiles()
        active = self.active_profile()
        app = self.app_settings()
        labels = self.labels()
        if labels is None:
            return WalletFile(wallet=wallet, profiles=profiles, active=active, app=app)
        applied = apply_labels(wallet, labels)
        return WalletFile(
            wallet=applied.wallet,
            profiles=profiles,
            labels=labels,
            label_warnings=applied.warnings,
            active=active,
            app=app,
        )

    # Labels (BIP-329 records, kept as they came)

    def labels(self) -> LabelFile | None:
        rows = self._db.execute("SELECT record FROM etiqueta ORDER BY seq").fetchall()
        if not rows and self.get_meta("labels") is None:
            return None
        return parse_jsonl("".join(r[0] + "\n" for r in rows))

    def set_labels(self, labels: LabelFile | None) -> None:
        with self._tx() as db:
            db.execute("DELETE FROM etiqueta")
            db.execute("DELETE FROM meta WHERE key = 'labels'")
            if labels is not None:
                db.execute("INSERT INTO meta VALUES ('labels', 'yes')")
                for seq, record in enumerate(labels.records):
                    db.execute(
                        "INSERT INTO etiqueta VALUES (?, ?)",
                        (seq, json.dumps(record, ensure_ascii=False)),
                    )
            self._bump(db)

    def upsert_label(self, record: Mapping[str, Any]) -> None:
        """Add a record, or replace the one with the same type and ref."""
        current = self.labels()
        records = [dict(r) for r in (current.records if current else ())]
        key = (record["type"], record["ref"])
        for i, r in enumerate(records):
            if (r["type"], r["ref"]) == key:
                records[i] = dict(record)
                break
        else:
            records.append(dict(record))
        self.set_labels(LabelFile(records=tuple(records)))

    # Profiles

    def profiles(self) -> dict[str, Profile]:
        raw = {
            name: json.loads(params)
            for name, params in self._db.execute("SELECT name, params FROM perfil")
        }
        return parse_profiles(raw)

    def active_profile(self) -> Profile:
        """The wallet's active profile (the default one if never set)."""
        return parse_active(self.get_json(ACTIVE_PROFILE_KEY))

    def set_active_profile(self, profile: Profile) -> None:
        self.set_json(ACTIVE_PROFILE_KEY, active_data(profile))

    def app_settings(self) -> AppSettings:
        return parse_app(self.get_json(APP_KEY))

    def set_app_settings(self, app: AppSettings) -> None:
        self.set_json(APP_KEY, app_data(app) or None)

    def save_profile(self, name: str, params: Mapping[str, Any]) -> None:
        parse_profiles({name: dict(params)})  # validates
        with self._tx() as db:
            db.execute(
                "INSERT INTO perfil VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET params = excluded.params",
                (name, json.dumps(dict(params))),
            )

    # Coinjoin candidates

    def candidates(self) -> dict[str, Candidate]:
        return {
            txid: Candidate(txid, CoinjoinStatus(status), coord)
            for txid, status, coord in self._db.execute(
                "SELECT txid, status, coordinator FROM coinjoin_candidato"
            )
        }

    def add_candidates(self, txids: Iterable[str]) -> list[str]:
        """Register new candidates as pending; returns the new ones."""
        known = self.candidates()
        new = [t for t in txids if t not in known]
        with self._tx() as db:
            for txid in new:
                db.execute(
                    "INSERT INTO coinjoin_candidato VALUES (?, ?, NULL)",
                    (txid, CoinjoinStatus.PENDING.value),
                )
        return new

    def set_candidate(
        self, txid: str, status: CoinjoinStatus, coordinator: str | None = None
    ) -> None:
        if txid not in self.candidates():
            raise StoreError(f"{txid} is not a coinjoin candidate")
        with self._tx() as db:
            db.execute(
                "UPDATE coinjoin_candidato SET status = ?, coordinator = ? "
                "WHERE txid = ?",
                (status.value, coordinator, txid),
            )
            self._bump(db)

    # Accepted warnings

    def record_warning(
        self, ref: str, rule: str, verdict: str, explanation: str, accepted: bool
    ) -> None:
        with self._tx() as db:
            db.execute(
                "INSERT INTO aviso (ref, rule, verdict, explanation, accepted) "
                "VALUES (?, ?, ?, ?, ?)",
                (ref, rule, verdict, explanation, int(accepted)),
            )

    def warnings(self) -> list[tuple[str, str, str, str, bool]]:
        return [
            (ref, rule, verdict, text, bool(acc))
            for ref, rule, verdict, text, acc in self._db.execute(
                "SELECT ref, rule, verdict, explanation, accepted FROM aviso "
                "ORDER BY id"
            )
        ]

    # Caches

    def refresh_caches(self, wallet: Wallet, profile: Profile) -> None:
        """Recompute ancestry and anonsets of every own coin for ``profile``."""
        engine = AnonsetEngine.for_wallet(wallet, profile)
        version = self.graph_version
        key = profile_key(profile)
        with self._tx() as db:
            db.execute("DELETE FROM ascendencia")
            db.execute("DELETE FROM anonset WHERE profile = ?", (key,))
            for coin in engine.graph.coins():
                gen = genome(wallet, coin, profile, engine=engine)
                for founder in sorted(gen.founders):
                    db.execute(
                        "INSERT INTO ascendencia VALUES (?, ?, ?)",
                        (coin, founder, version),
                    )
                for observer, value in gen.anonset.items():
                    db.execute(
                        "INSERT INTO anonset VALUES (?, ?, ?, ?, ?, ?)",
                        (coin, key, observer, value, gen.blind_hops, version),
                    )

    def cached_anonsets(self, profile: Profile) -> dict[str, dict[str, float]] | None:
        """Anonsets by coin and observer, or ``None`` if the cache is stale."""
        rows = self._db.execute(
            "SELECT utxo, observer, value, graph_version FROM anonset "
            "WHERE profile = ?",
            (profile_key(profile),),
        ).fetchall()
        if not rows or any(r[3] != self.graph_version for r in rows):
            return None
        result: dict[str, dict[str, float]] = {}
        for coin, observer, value, _ in rows:
            result.setdefault(coin, {})[observer] = value
        return result


def _cuts_json(wallet: Wallet) -> str | None:
    """The cuts a wallet file declared (meta key ``cuts``). A data directory
    keeps its cuts in the labels instead, so this is usually empty."""
    if not wallet.cuts:
        return None
    return json.dumps(
        [
            {
                "id": c.id,
                "kind": c.kind.value,
                "sent": list(c.sent),
                "returns": list(c.returns),
                "addresses": list(c.addresses),
            }
            for c in wallet.cuts
        ]
    )


def _revealed_json(wallet: Wallet) -> str | None:
    """The revelations a wallet file declared (meta key ``revealed``). A
    data directory keeps them in the labels instead (``tgc:rev:NAME``)."""
    if not wallet.revealed:
        return None
    return json.dumps(
        {name: sorted(coins) for name, coins in sorted(wallet.revealed.items())}
    )


def _cut_settings_json(settings: Settings) -> str | None:
    """The cut settings that differ from the defaults, as JSON (meta key
    ``cut_settings``), or None when there are none."""
    data: dict[str, Any] = {}
    for key, value in (
        ("min_wait_blocks", settings.cut_min_wait_blocks),
        ("amount_tolerance", settings.cut_amount_tolerance),
        ("min_amount", settings.cut_min_amount),
        ("planned_payment", settings.planned_payment),
    ):
        if value is not None:
            data[key] = value
    if settings.cut_offer is not None:
        data["offer"] = settings.cut_offer.value
    if settings.cut_fees:
        data["fees"] = {
            k.value: {"rate": f.rate, "fixed": f.fixed}
            for k, f in settings.cut_fees.items()
        }
    return json.dumps(data, sort_keys=True) if data else None


def encrypt_copy(plain: Path, copy: Path, password: str) -> None:
    """Write an encrypted copy of the plain store ``plain`` to ``copy`` and
    check that it holds the same rows, table by table. ``plain`` is left as
    it was; a ``copy`` left by an earlier attempt is replaced. Raises
    ``StoreError`` if the copy differs."""
    if not is_plaintext(plain):
        raise StoreError(f"{plain}: not a plain store")
    copy.unlink(missing_ok=True)
    salt = os.urandom(SALT_SIZE)
    db = sqlcipher3.connect(str(plain))
    try:
        db.execute("PRAGMA cipher_log_level = NONE")
        db.execute(
            f"ATTACH DATABASE ? AS secret KEY {_raw_key(password, salt)}", (str(copy),)
        )
        db.execute("SELECT sqlcipher_export('secret')")
        db.execute("DETACH DATABASE secret")
    finally:
        db.close()
    old = sqlite3.connect(plain)
    new = _connect_encrypted(copy, password)
    try:
        same = _rows(old) == _rows(new)
    finally:
        old.close()
        new.close()
    if not same:
        raise StoreError(f"{copy}: the encrypted copy differs from {plain}")


def _rows(db: sqlite3.Connection) -> dict[str, list[tuple[Any, ...]]]:
    names = [
        r[0]
        for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        )
    ]
    return {n: sorted(db.execute(f'SELECT * FROM "{n}"'), key=repr) for n in names}
