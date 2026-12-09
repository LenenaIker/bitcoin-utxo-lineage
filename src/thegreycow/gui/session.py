"""What the demo shows, computed by the core, without Qt.

A ``DemoSession`` holds one wallet in memory (the model types are immutable,
so nothing is ever written back to the file it came from) and asks the core
for every number and sentence the window shows. The window only lays them
out; the window is kept free of model logic.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from thegreycow.core import (
    DEFAULT_LANG,
    GROUP_NAMES,
    AnonsetEngine,
    Edit,
    ExclusionAdvice,
    FounderClass,
    Genome,
    Group,
    LineageTree,
    MaxSpend,
    Observer,
    Pockets,
    Profile,
    Report,
    ScriptType,
    Selection,
    SpendRequest,
    TxType,
    Wallet,
    add_consolidation,
    add_deposit,
    add_payment,
    add_round,
    evaluate_spend,
    exclusions,
    genome,
    genome_lines,
    lineage_tree,
    max_spend,
    message,
    pending_ancestry,
    pockets,
    profile_changes,
    profile_name,
    select_coins,
)
from thegreycow.examples import is_scenario_file, load_all, load_scenario
from thegreycow.gui.preferences import Draft
from thegreycow.wallet_file import WalletFile, load, save, validate

ACTIVE = "active"
"""The wallet's active profile, the only one the windows show; the settings
window changes it."""


@dataclass(frozen=True)
class CoinRow:
    coin: str
    amount: int
    group: str
    """Group name in the session language; empty while unlabelled."""
    origin: str
    """Tags of the coin's founders (``KYC:Kraken``); empty while unlabelled."""
    group_id: int | None
    """The group itself, for the colour of the list; None while unlabelled."""
    chain: float
    recipient: float
    rounds_left: int | None


@dataclass(frozen=True)
class DemoSession:
    title: str
    wallet_file: WalletFile
    source: Path | None = None
    lang: str = DEFAULT_LANG
    change_types: tuple[ScriptType, ...] | None = None
    """Script types the wallet makes change with (one per descriptor of a
    data directory); None keeps the selector's default."""
    pending: frozenset[str] = frozenset()
    """Coinjoin candidates of a data directory still to confirm or reject."""
    stop_gap: int | None = None
    """Sync gap of a data directory; None for a wallet file."""
    proxy: str | None = None
    """Proxy setting of a data directory; None for a wallet file."""
    clearnet: bool | None = None
    """Electrum without Tor allowed; None without Electrum."""

    @property
    def wallet(self) -> Wallet:
        return self.wallet_file.wallet

    def profile(self, name: str) -> Profile:
        """``ACTIVE`` or the name of a wallet profile."""
        if name == ACTIVE:
            return self.wallet_file.active
        return self.wallet_file.profiles[name]

    def profile_label(self, name: str) -> str:
        """How a profile is called on screen: "Por defecto", or "Por
        defecto, con cambios" when the active one has changes."""
        prof = self.profile(name)
        label = profile_name(prof, self.lang)
        if profile_changes(prof):
            return message("profile_with_changes", self.lang, name=label)
        return label

    def coins(self, profile: str = ACTIVE) -> list[CoinRow]:
        """Unspent own coins, in wallet order."""
        wallet = self.wallet_file.wallet
        prof = self.profile(profile)
        engine = AnonsetEngine.for_wallet(wallet, prof)
        outputs = wallet.outputs()
        rows = []
        for coin in wallet.unspent():
            gen = genome(wallet, coin, prof, engine=engine, lang=self.lang)
            rows.append(
                CoinRow(
                    coin=coin,
                    amount=outputs[coin][1].amount,
                    group=""
                    if gen.group is None
                    else GROUP_NAMES[gen.group][self.lang],
                    origin=""
                    if gen.group is None
                    else origin_text(wallet, gen.founders),
                    group_id=None if gen.group is None else int(gen.group),
                    chain=gen.anonset[str(Observer.CHAIN)],
                    recipient=gen.anonset[str(Observer.RECIPIENT)],
                    rounds_left=gen.rounds_left,
                )
            )
        return rows

    def genome(self, coin: str, profile: str) -> Genome:
        return genome(
            self.wallet_file.wallet, coin, self.profile(profile), lang=self.lang
        )

    def max_spend(
        self, profile: str, feerate: float, destination: str | None = None
    ) -> MaxSpend:
        """The most that can be sent in one transaction, as ``tgc max``."""
        return max_spend(
            self.wallet, self.profile(profile), feerate, destination, lang=self.lang
        )

    def exclusions(self, profile: str, group: Group | None) -> ExclusionAdvice:
        """What to exclude from the next round, as ``tgc exclusions``."""
        return exclusions(
            self.wallet, self.profile(profile), group=group, lang=self.lang
        )

    def pockets(self, profile: str, feerate: float) -> Pockets:
        """The pockets of the wallet, as ``tgc pockets``."""
        return pockets(self.wallet, self.profile(profile), feerate, lang=self.lang)

    def pending_ancestry(self, coins: Sequence[str]) -> dict[str, tuple[str, ...]]:
        """Pending candidates in the lineage of ``coins``, as the note of
        ``tgc eval`` and ``tgc send``: candidate txid -> its descendants."""
        return pending_ancestry(self.wallet, coins, self.pending)

    def tree(self, coins: str | Sequence[str]) -> LineageTree:
        """The ancestry of one coin, or the union of several."""
        return lineage_tree(self.wallet_file.wallet, coins)

    def genome_text(self, coin: str, profile: str) -> list[str]:
        return genome_lines(
            self.genome(coin, profile),
            self.wallet_file.wallet,
            self.profile(profile),
            self.lang,
        )

    def evaluate(
        self,
        coins: Sequence[str],
        *,
        height: int | None = None,
        destination: str | None = None,
    ) -> Report:
        """The spend of ``coins`` with the active profile, as ``tgc eval``."""
        wallet = self.wallet_file.wallet
        at = wallet.tip_height if height is None else height
        return evaluate_spend(
            wallet,
            list(coins),
            self.profile(ACTIVE),
            height=at,
            destination=destination,
            lang=self.lang,
        )

    def select(
        self,
        amount: int,
        feerate: float,
        profile: str,
        destination: str | None = None,
        exclude: Collection[str] = (),
    ) -> Selection:
        """The best combinations for a payment, as ``tgc send`` (no PSBT);
        ``exclude`` are the coins ticked "not in the Selector"."""
        wallet = self.wallet_file.wallet
        request = SpendRequest(
            amount=amount,
            feerate=feerate,
            destination=destination,
            height=wallet.tip_height,
        )
        if self.change_types is not None:
            request = replace(request, change_types=self.change_types)
        return select_coins(
            wallet, self.profile(profile), request, lang=self.lang, exclude=exclude
        )


def draft(session: DemoSession) -> Draft:
    """Every setting of the session, for the settings window."""
    wf = session.wallet_file
    return Draft(
        profile=wf.active,
        settings=wf.wallet.settings,
        app=wf.app,
        stop_gap=session.stop_gap,
        proxy=session.proxy,
        clearnet=session.clearnet,
    )


def with_draft(session: DemoSession, d: Draft) -> DemoSession:
    """The session with the settings of ``d``, in memory: the demo keeps
    them until it exports, and a data directory saves them first."""
    wf = session.wallet_file
    wallet = replace(wf.wallet, settings=d.settings)
    validate(wallet)
    wf = replace(wf, wallet=wallet, active=d.profile, app=d.app)
    return replace(
        session,
        wallet_file=wf,
        stop_gap=d.stop_gap,
        proxy=d.proxy,
        clearnet=d.clearnet,
    )


@dataclass(frozen=True)
class Edited:
    session: DemoSession
    edit: Edit


def _edited(session: DemoSession, edit: Edit) -> Edited:
    """The session over the edited wallet, once the periphery accepts it
    (``validate`` raises ``WalletFileError`` otherwise)."""
    validate(edit.wallet)
    wf = replace(session.wallet_file, wallet=edit.wallet)
    return Edited(replace(session, wallet_file=wf), edit)


def deposit(
    session: DemoSession, amount: int, cls: FounderClass | None, provider: str | None
) -> Edited:
    return _edited(session, add_deposit(session.wallet, amount, cls, provider))


def coinjoin(
    session: DemoSession,
    coins: Sequence[str],
    denomination: int,
    own_outputs: int,
    k: int,
    foreign_inputs: int,
    *,
    fee: int = 0,
    coordinator: str | None = None,
    remixed: int = 0,
) -> Edited:
    """``remixed``: foreign inputs that are foreign equal outputs of the round
    that made the first chosen coin, at that coin's amount."""
    foreign_from: dict[str, dict[int, int]] = {}
    if remixed:
        outputs = session.wallet.outputs()
        source, out = outputs[coins[0]]
        if source.type is TxType.COINJOIN:
            foreign_from = {source.id: {out.amount: remixed}}
    edit = add_round(
        session.wallet,
        coins,
        denomination=denomination,
        own_outputs=own_outputs,
        k=k,
        foreign_inputs=foreign_inputs,
        fee=fee,
        coordinator=coordinator,
        foreign_from=foreign_from,
    )
    return _edited(session, edit)


def payment(
    session: DemoSession,
    coins: Sequence[str],
    amount: int,
    *,
    fee: int = 0,
    address: str | None = None,
) -> Edited:
    edit = add_payment(session.wallet, coins, amount, fee=fee, address=address)
    return _edited(session, edit)


def consolidation(
    session: DemoSession, coins: Sequence[str], *, fee: int = 0
) -> Edited:
    return _edited(session, add_consolidation(session.wallet, coins, fee=fee))


def export(session: DemoSession, path: Path) -> None:
    """Write the session's wallet to a new YAML file (never the source)."""
    if session.source is not None and path.resolve() == session.source.resolve():
        raise ValueError("export to a new file, not over the original")
    save(session.wallet_file, path)


def open_source(path: Path | None, lang: str = DEFAULT_LANG) -> list[DemoSession]:
    """The sessions the demo offers: the bundled examples when ``path`` is
    None, every YAML file of a directory, or a single wallet or scenario
    file."""
    if path is None:
        return [_from_scenario(s.path, lang) for s in load_all()]
    if path.is_dir():
        return [open_file(p, lang) for p in sorted(path.glob("*.yaml"))]
    return [open_file(path, lang)]


def open_file(path: Path, lang: str = DEFAULT_LANG) -> DemoSession:
    if is_scenario_file(path):
        return _from_scenario(path, lang)
    return DemoSession(title=path.stem, wallet_file=load(path), source=path, lang=lang)


def _from_scenario(path: Path, lang: str) -> DemoSession:
    sc = load_scenario(path)
    return DemoSession(
        title=f"{sc.id}: {sc.title}", wallet_file=sc.wallet_file, source=path, lang=lang
    )


def _group_name(gen: Genome, lang: str) -> str:
    return "" if gen.group is None else GROUP_NAMES[gen.group][lang]


ORIGINS_SHOWN = 2
"""Founder tags spelled out in the list; the rest are counted."""


def origin_text(wallet: Wallet, founders: frozenset[str]) -> str:
    """The tags of a coin's founders, as the user wrote them when labelling:
    ``KYC:Kraken``, or ``F2F-anon + KYC:Kraken``, or the first two and how
    many more."""
    tags = sorted(
        {
            f"{f.cls.value}:{f.provider}" if f.provider else f.cls.value
            for f in (wallet.founder(fid) for fid in founders)
        }
    )
    shown = " + ".join(tags[:ORIGINS_SHOWN])
    rest = len(tags) - ORIGINS_SHOWN
    return f"{shown} +{rest}" if rest > 0 else shown
