"""A real wallet in the app: a data directory, without Qt.

``RealWallet`` does what ``tgc`` does on a data directory, through
``thegreycow.datadir``, and hands the window a ``DemoSession`` over what the
store holds, so every view of the demo shows the real coins with the same
numbers and sentences. Each call opens and
closes the store, so a sync running in another thread never shares a SQLite
connection with the window. The password stays in memory for the whole
session (the store derives its key once per process, so reopening is cheap).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from thegreycow import datadir, revdata
from thegreycow.bip329 import Applied, LabelWarning, apply_labels, dumps, load_labels
from thegreycow.bip329 import export_records as _export_records
from thegreycow.cbf import ProgressFn
from thegreycow.core import DEFAULT_LANG, FeePlan, Profile, Report, Suggestion
from thegreycow.datadir import CandidateRow
from thegreycow.files import write_private
from thegreycow.gui.preferences import Draft
from thegreycow.gui.session import DemoSession
from thegreycow.psbt import Built
from thegreycow.store import CoinjoinStatus, Store
from thegreycow.sync import (
    ChainConfig,
    ChainSource,
    SourceKind,
    SyncReport,
    save_config,
    sync,
)


@dataclass(frozen=True)
class Exported:
    records: int
    warnings: tuple[LabelWarning, ...]


def sync_dir(wallet: RealWallet, progress: ProgressFn | None = None) -> SyncReport:
    """``tgc sync`` (reads the chain through Electrum or compact block
    filters; slow, so the window runs it in a thread)."""
    with wallet.store() as store:
        return sync(store, progress)


@dataclass(frozen=True)
class RealWallet:
    path: Path
    lang: str = DEFAULT_LANG
    password: str = field(default="", repr=False)

    @classmethod
    def create(
        cls,
        path: Path,
        config: ChainConfig,
        lang: str = DEFAULT_LANG,
        password: str = "",
    ) -> RealWallet:
        """``tgc init``."""
        datadir.create(path, config, password)
        return cls(path, lang, password)

    def store(self) -> Store:
        return datadir.open_store(self.path, self.password)

    def reads_filters(self) -> bool:
        """The chain comes from compact block filters, without a mempool."""
        with self.store() as store:
            return datadir.config_of(store).source is SourceKind.CBF

    @property
    def encrypted(self) -> bool:
        return not datadir.is_plain(self.path)

    def change_password(self, password: str) -> RealWallet:
        """``tgc passwd``; the wallet with the new password."""
        with self.store() as store:
            store.change_password(password)
        return replace(self, password=password)

    def encrypt(self, password: str) -> list[Path]:
        """First half of ``tgc encrypt``: the checked copy and the files that
        would go (``finish_encrypt`` deletes them)."""
        return datadir.encrypt(self.path, password)

    def finish_encrypt(self, password: str) -> RealWallet:
        datadir.finish_encrypt(self.path)
        return replace(self, password=password)

    def discard_encrypt(self) -> None:
        datadir.discard_encrypt(self.path)

    def session(self) -> DemoSession:
        """What the store holds now, as a session of the demo's views."""
        with self.store() as store:
            wf = store.load()
            change = datadir.change_types(store)
            waiting = datadir.pending(store)
            config = datadir.config_of(store)
        return DemoSession(
            title=self.path.name,
            wallet_file=wf,
            source=None,
            lang=self.lang,
            change_types=change,
            pending=waiting,
            stop_gap=config.stop_gap,
            proxy=config.proxy,
            clearnet=config.clearnet if config.electrum else None,
        )

    def save_settings(self, d: Draft) -> None:
        """Write what the settings window accepted: the active profile, the
        groups and fees, the app settings, and the sync gap, the proxy and
        the clearnet permission."""
        with self.store() as store:
            store.set_active_profile(d.profile)
            store.save_settings(d.settings)
            store.set_app_settings(d.app)
            if d.stop_gap is not None:
                config = datadir.config_of(store)
                changed = replace(config, stop_gap=d.stop_gap)
                if d.proxy is not None:
                    changed = replace(changed, proxy=d.proxy)
                if d.clearnet is not None:
                    changed = replace(changed, clearnet=d.clearnet)
                if changed != config:
                    save_config(store, changed)

    def deposits(self) -> list[str]:
        with self.store() as store:
            return datadir.deposits(store.load_wallet())

    def unlabelled(self) -> list[str]:
        """With the BIP-329 tags applied, as the window shows the coins."""
        with self.store() as store:
            return datadir.unlabelled(store.load().wallet)

    def suggested(self) -> int:
        """How many unlabelled coins have a class suggestion."""
        with self.store() as store:
            return sum(
                1 for found in datadir.suggestions(store, self.lang).values() if found
            )

    def suggestions_for(self, ref: str) -> list[Suggestion]:
        """Class suggestions of a deposit or coin (``tgc label <ref>``)."""
        with self.store() as store:
            return datadir.suggestions_for(store, ref, self.lang)

    def label(self, ref: str, tag: str) -> str:
        """``tgc label``: the BIP-329 label as it is now."""
        with self.store() as store:
            return str(datadir.label(store, ref, tag)["label"])

    def payjoin_note(self, ref: str) -> str | None:
        """The line about groups a labelled payjoin joined, if any."""
        with self.store() as store:
            return datadir.payjoin_note(store, ref, self.lang)

    def candidates(self) -> list[CandidateRow]:
        with self.store() as store:
            return datadir.candidates(store, self._source(store))

    def pending(self) -> frozenset[str]:
        with self.store() as store:
            return datadir.pending(store)

    def set_candidate(
        self, txid: str, status: CoinjoinStatus, coordinator: str | None = None
    ) -> None:
        """``tgc coinjoin confirm|reject``."""
        with self.store() as store:
            datadir.set_candidate(store, self._source(store), txid, status, coordinator)

    # Revealed coins

    def reveal(
        self, name: str, text: str, *, apply: bool = True
    ) -> revdata.RevealCount:
        """``tgc reveal DIR NAME --file``, from pasted or loaded text."""
        with self.store() as store:
            return revdata.reveal(
                store, self._source(store), name, revdata.rows(text), apply=apply
            )

    def drop_revelation(self, name: str) -> int:
        """``tgc reveal DIR NAME --drop``."""
        with self.store() as store:
            return revdata.drop(store, name)

    def revelations(self) -> list[revdata.Revelation]:
        """``tgc reveal DIR``."""
        with self.store() as store:
            return revdata.revelations(store.load().wallet, store.labels())

    def import_labels(self, path: Path) -> Applied:
        """``tgc labels import``: keeps every record and says what it assigns."""
        labels = load_labels(path)
        with self.store() as store:
            wallet = store.load_wallet()
            datadir.import_labels(store, labels)
        return apply_labels(wallet, labels)

    def export_labels(
        self, path: Path, profile: Profile, *, with_summary: bool
    ) -> Exported:
        """``tgc labels export`` to a new file."""
        if path.exists():
            raise datadir.DataDirError("cli_exists", path=path)
        with self.store() as store:
            wf = store.load()
        records, warnings = _export_records(
            wf.wallet,
            wf.labels,
            profile,
            with_summary=with_summary,
        )
        write_private(path, dumps(records))
        return Exported(len(records), (*wf.label_warnings, *warnings))

    def write_psbt(
        self,
        path: Path,
        coins: Sequence[str],
        destination: str,
        amount: int,
        fees: FeePlan,
        report: Report,
    ) -> Built:
        """``tgc send --psbt``: an unsigned PSBT in a new file. The app never
        signs or broadcasts."""
        if path.exists():
            raise datadir.DataDirError("cli_exists", path=path)
        with self.store() as store:
            built = datadir.build_psbt(
                store, self._source(store), coins, destination, amount, fees, report
            )
        datadir.write_psbt(built, path)
        return built

    def _source(self, store: Store) -> ChainSource:
        return ChainSource(store, datadir.config_of(store))
