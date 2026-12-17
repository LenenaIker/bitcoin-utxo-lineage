"""Domain types: founders, classes, groups, transactions and coinjoin rounds.

A wallet is described as a list of transactions. Outputs marked ``own`` are
UTXOs of the wallet; receive outputs carry the founder (external origin) the
user labelled them with. Everything else (lineage, anonsets, verdicts) is
derived from this description and never stored here.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from functools import cached_property


class FounderClass(StrEnum):
    """Origin class of a founder (design v2, "Fundadores, clases y grupos")."""

    KYC = "KYC"
    ID = "ID"
    UNK = "UNK"
    P2P_TRACE = "P2P-trace"
    F2F_KNOWN = "F2F-known"
    F2F_ANON = "F2F-anon"
    MIN = "MIN"
    REV = "REV"
    """Not an origin: a revelation.
    Someone holds data that ties the coins of a revealed cluster to their
    owner. Only revelation founders (``revelation_founder``) have it."""


class Group(IntEnum):
    """Traceability group. Coins of different groups never merge in strict mode."""

    UNTRACED = 0
    FINANCIAL_TRAIL = 1
    IDENTIFIED = 2


class TxType(StrEnum):
    """What a transaction is for the model."""

    RECEIVE = "receive"
    NORMAL = "normal"
    COINJOIN = "coinjoin"
    PAYJOIN = "payjoin"
    """Own and foreign inputs without being a coinjoin. Received when
    ``Tx.incoming`` is set, sent otherwise."""


PAYJOIN_ROOT_SUFFIX = "payjoin"


def payjoin_root(tx_id: str) -> str:
    """Id of the virtual root that stands for the sats a payjoin brought in."""
    return f"{tx_id}:{PAYJOIN_ROOT_SUFFIX}"


PAYEE_SUFFIX = "payee"


def payee_founder(tx_id: str) -> str:
    """Id of the founder that stands for whoever received a payment. It
    enters the genome of the payment's change: the recipient saw it.
    Declared with a ``tgc:CLASS`` tag on the payment's ``tx`` label; until
    then the change has an unlabelled root (R0), a task for the user."""
    return f"{tx_id}:{PAYEE_SUFFIX}"


def is_payee_founder(founder_id: str) -> bool:
    """Whether the id is the founder of a declared payment recipient
    (``txid:payee``)."""
    _tx_id, sep, suffix = founder_id.rpartition(":")
    return bool(sep) and suffix == PAYEE_SUFFIX


def payjoin_txid(coin: str) -> str | None:
    """The payjoin txid of a virtual root id, or None for any other id."""
    tx_id, sep, suffix = coin.rpartition(":")
    return tx_id if sep and suffix == PAYJOIN_ROOT_SUFFIX else None


ORIGIN_CLASSES: tuple[FounderClass, ...] = tuple(
    c for c in FounderClass if c is not FounderClass.REV
)
"""The classes a deposit can be labelled with: every one but REV."""

REVELATION_PREFIX = "rev:"
REVELATION_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
"""Name of a revelation: what goes after ``tgc:rev:`` in a label."""


def revelation_founder(name: str) -> str:
    """Id of the founder that stands for revelation ``name``: it enters the
    genome of every coin whose lineage touches a revealed cluster."""
    return f"{REVELATION_PREFIX}{name}"


def is_revelation_founder(founder_id: str) -> bool:
    """Whether the id is the founder of a revelation (``rev:NAME``)."""
    return founder_id.startswith(REVELATION_PREFIX)


@dataclass(frozen=True)
class Founder:
    """An external origin: one deposit coming from outside the wallet."""

    id: str
    cls: FounderClass
    provider: str | None = None
    method: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class Output:
    """An output of a transaction. ``own`` marks the wallet's; a deposit carries its
    ``founder`` (its origin) once labelled."""

    id: str
    amount: int
    own: bool
    founder: str | None = None
    address: str | None = None
    vout: int | None = None
    """Position in the real transaction, when known (synced wallets keep only
    some outputs, so the position in ``Tx.outputs`` is not always it)."""


@dataclass(frozen=True)
class RoundInfo:
    """What the wallet knows about a coinjoin round it took part in.

    ``k`` maps each denomination (sats) to the number of equal outputs of that
    amount in the round. ``k_pair`` maps a denomination to the number of
    participants that could have produced two outputs of that amount.
    """

    k: Mapping[int, int]
    foreign_inputs: int
    k_pair: Mapping[int, int] = field(default_factory=dict)
    coordinator: str | None = None
    foreign_from: Mapping[str, Mapping[int, int]] = field(default_factory=dict)
    """Foreign inputs of this round that are foreign equal outputs of an
    earlier round of our lineage: ``{round_txid: {amount: count}}``. Used for
    remix penalties."""


@dataclass(frozen=True)
class Incoming:
    """The sats a received payjoin brought in from the other party.

    They are a deposit like any receive: ``founder`` is None until the user
    labels it, and R0 blocks every own output of the payjoin until then.
    """

    amount: int
    founder: str | None = None


@dataclass(frozen=True)
class Tx:
    """A transaction of the wallet: its own inputs, the outputs the model keeps and, for
    a coinjoin, the round."""

    id: str
    type: TxType
    inputs: tuple[str, ...]
    outputs: tuple[Output, ...]
    height: int | None = None
    round: RoundInfo | None = None
    incoming: Incoming | None = None
    """Only on a received payjoin."""


class CutKind(StrEnum):
    """Service a trail cut goes through."""

    FEDIMINT = "fedimint"
    CASHU = "cashu"
    MONERO = "monero"
    ZCASH = "zcash"
    OTHER = "other"


class CutOffer(StrEnum):
    """When the Selector offers a cut: only when nothing can be sent without
    a block, or also when everything left has a strong warning."""

    BLOCK = "block"
    SERIOUS = "serious"


@dataclass(frozen=True)
class CutFee:
    """What a kind of cut costs: ``rate`` of the amount plus ``fixed`` sats,
    besides the mining fee of each outgoing transaction."""

    rate: float
    fixed: int = 0


@dataclass(frozen=True)
class Cut:
    """A roundtrip, named cut in the code and in the labels: own coins sent out
    to a service that unlinks them, and the deposits that came back.

    ``sent`` are own outputs; each one is spent, whole, by a transaction that
    pays the service. ``returns`` are receive outputs. ``addresses`` are the
    return addresses the user reserved: a deposit to one of them is a return.
    """

    id: str
    kind: CutKind = CutKind.OTHER
    sent: tuple[str, ...] = ()
    returns: tuple[str, ...] = ()
    addresses: tuple[str, ...] = ()


@dataclass(frozen=True)
class Settings:
    """User settings that change how the model classifies coins."""

    group_overrides: Mapping[FounderClass, Group] = field(default_factory=dict)
    remix_fee_per_round: int | None = None
    long_term_feerate: float | None = None
    """sat/vB at which the change will be spent later; ``None``: the default
    of ``thegreycow.core.select.fees``."""
    cut_min_wait_blocks: int | None = None
    """A cut whose first return comes sooner after its last outgoing
    transaction is weak; ``None``: ``cuts.DEFAULT_MIN_WAIT_BLOCKS``."""
    cut_amount_tolerance: float | None = None
    """A return transaction within this fraction of an outgoing amount makes
    the cut weak; ``None``: ``cuts.DEFAULT_AMOUNT_TOLERANCE``."""
    cut_min_amount: int | None = None
    """Smallest coin the planner sends to a cut; ``None``: the default."""
    cut_fees: Mapping[CutKind, CutFee] = field(default_factory=dict)
    """Fees per kind of cut that replace the defaults of ``cuts``."""
    cut_offer: CutOffer | None = None
    """``None``: by profile (``cuts.offer``)."""
    planned_payment: int | None = None
    """Sats of the large payment the user expects to make, to warn ahead of
    time when it no longer fits without a block."""


@dataclass(frozen=True)
class Wallet:
    """The model of a wallet: founders, transactions (parents before children), settings
    and cuts. Immutable; the views below are computed once."""

    founders: Mapping[str, Founder]
    transactions: tuple[Tx, ...]
    settings: Settings = field(default_factory=Settings)
    tip_height: int | None = None
    """Height of the chain tip at the last sync; ``None`` for wallet files."""
    cuts: tuple[Cut, ...] = ()
    """Trail cuts, from the ``tgc:cut:ID`` tags of the labels."""
    pending_coinjoins: frozenset[str] = frozenset()
    """Coinjoin candidates the user has not confirmed or rejected yet. They
    are normal transactions in the model, but they have foreign inputs, so
    their unconfirmed change is not trusted (``waiting_confirmation``)."""
    revealed: Mapping[str, frozenset[str]] = field(default_factory=dict)
    """Revelations, from the ``tgc:rev:NAME`` words of the labels: name ->
    the own coins revealed directly.
    The graph extends each one to the transparent clusters of its coins."""

    def founder(self, founder_id: str) -> Founder:
        """A founder by id, a declared payment recipient and the founder of
        a revelation (``revelation_founder``) included."""
        found = self.founders.get(founder_id)
        if found is not None:
            return found
        name = founder_id.removeprefix(REVELATION_PREFIX)
        if is_revelation_founder(founder_id) and name in self.revealed:
            return Founder(id=founder_id, cls=FounderClass.REV, provider=name)
        raise KeyError(founder_id)

    # The views below are computed once per wallet: the model types are
    # immutable, so they cannot go stale (``dataclasses.replace`` gives a
    # new wallet with empty caches). Each method returns a fresh container,
    # so a caller that changes it does not change the wallet.

    def tx(self, tx_id: str) -> Tx:
        try:
            return self._tx_by_id[tx_id]
        except KeyError:
            raise KeyError(tx_id) from None

    def outputs(self) -> dict[str, tuple[Tx, Output]]:
        """Every output by id, with the transaction that created it."""
        return dict(self._outputs)

    def spent_by(self) -> dict[str, Tx]:
        """Map from output id to the transaction that spends it."""
        return dict(self._spent_by)

    def waiting_confirmation(self) -> list[str]:
        """Unspent own coins that the Selector, the maximums and the pockets
        leave out until they confirm, as Bitcoin Core's
        ``CachedTxIsTrusted``: an unconfirmed transaction counts only if
        every input is ours and every parent counts. What others sent and
        anything with a foreign input (coinjoins, candidates, payjoins)
        waits. Only when the wallet knows the chain tip: without it heights
        are optional and nothing waits.
        """
        return list(self._waiting)

    def unspent(self) -> list[str]:
        """Ids of own outputs not spent by any transaction of the wallet."""
        return list(self._unspent)

    def is_unspent(self, coin: str) -> bool:
        """``coin`` is an own output not spent by the wallet."""
        return coin in self._unspent_set

    @cached_property
    def _tx_by_id(self) -> dict[str, Tx]:
        by_id: dict[str, Tx] = {}
        for tx in self.transactions:
            by_id.setdefault(tx.id, tx)  # the first one, as a linear search
        return by_id

    @cached_property
    def _outputs(self) -> dict[str, tuple[Tx, Output]]:
        return {out.id: (tx, out) for tx in self.transactions for out in tx.outputs}

    @cached_property
    def _spent_by(self) -> dict[str, Tx]:
        return {inp: tx for tx in self.transactions for inp in tx.inputs}

    @cached_property
    def _unspent(self) -> tuple[str, ...]:
        spent = self._spent_by
        return tuple(
            out.id
            for tx in self.transactions
            for out in tx.outputs
            if out.own and out.id not in spent
        )

    @cached_property
    def _unspent_set(self) -> frozenset[str]:
        return frozenset(self._unspent)

    @cached_property
    def _waiting(self) -> tuple[str, ...]:
        if self.tip_height is None:
            return ()
        created: dict[str, Tx] = {}
        trusted: dict[str, bool] = {}
        for tx in self.transactions:  # parents come before their children
            if tx.height is not None:
                trusted[tx.id] = True
            else:
                trusted[tx.id] = (
                    tx.type is TxType.NORMAL
                    and tx.id not in self.pending_coinjoins
                    and all(trusted[created[i].id] for i in tx.inputs)
                )
            for out in tx.outputs:
                created[out.id] = tx
        return tuple(c for c in self._unspent if not trusted[created[c].id])
