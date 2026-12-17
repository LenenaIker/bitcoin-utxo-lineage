"""From chain transactions to the wallet model, with coinjoin detection.

``ChainTx`` is what the chain says about a transaction of the wallet, without
BDK types, so the conversion is a pure function that tests can feed directly.
``sync.py`` builds them from BDK.

Conversion:

- No own inputs: a **receive**. Only own outputs are kept.
- Own inputs and the shape of a coinjoin (``looks_like_coinjoin``): a
  **candidate**. It only counts as a coinjoin once the user confirms it; until
  then it is a normal transaction, which is the pessimistic reading, and the
  sync warns. ``RoundInfo`` comes from the chain: ``k`` counts every output of
  each repeated amount, ``foreign_inputs`` the inputs that are not ours, and
  ``foreign_from`` the foreign inputs that spend foreign equal outputs of an
  earlier confirmed coinjoin of our history. Only own outputs are kept.
- Own inputs and no coinjoin shape: **normal**. Own outputs and payments are
  kept.
- Own and foreign inputs without being a coinjoin (no coinjoin shape, or a
  candidate the user rejected): a **payjoin**. The balance ``own outputs - own
  inputs`` says which side we
  are. Above zero it is *received*: only own outputs are kept and the sats
  that came in are an ``Incoming`` deposit with its own founder (the
  virtual root ``txid:payjoin``). Otherwise it is *sent*: every output is
  kept, the foreign ones as payments.

Ids are real: ``txid`` for transactions and ``txid:vout`` for outputs.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from thegreycow.core.model.domain import (
    Founder,
    Incoming,
    Output,
    RoundInfo,
    Settings,
    Tx,
    TxType,
    Wallet,
    payjoin_root,
)
from thegreycow.core.model.graph import AncestryGraph
from thegreycow.core.presentation.explain import fmt_number, message

MIN_OWN_INPUTS = 1
MIN_FOREIGN_INPUTS = 2
MIN_EQUAL_OUTPUTS = 2
"""Shape thresholds."""


@dataclass(frozen=True)
class ChainInput:
    """An input as the chain gives it: the outpoint it spends."""

    txid: str
    vout: int

    @property
    def ref(self) -> str:
        return f"{self.txid}:{self.vout}"


@dataclass(frozen=True)
class ChainOutput:
    """An output as the chain gives it; ``own`` when it pays one of the wallet's
    scripts."""

    vout: int
    amount: int
    own: bool
    address: str | None = None


@dataclass(frozen=True)
class ChainTx:
    """A transaction as a sync reads it from the chain, before it becomes part of the
    model."""

    txid: str
    inputs: tuple[ChainInput, ...]
    outputs: tuple[ChainOutput, ...]
    height: int | None = None
    """Confirmation height; ``None`` while unconfirmed."""
    seen: int = 0
    """Order hint for unconfirmed transactions (first seen, unix time)."""


class SyncWarningKind(StrEnum):
    """The kinds of ``SyncWarning``."""

    PENDING_COINJOIN = "pending_coinjoin"
    """Looks like a coinjoin; treated as normal until the user confirms it."""
    PAYJOIN_RECEIVED = "payjoin_received"
    """A received payjoin whose incoming sats are not labelled yet (R0)."""
    PAYJOIN_SENT = "payjoin_sent"
    """A sent payjoin: informative, nothing to label."""


@dataclass(frozen=True)
class SyncWarning:
    """Something a sync tells the user about one transaction."""

    kind: SyncWarningKind
    txid: str
    amount: int | None = None
    """Incoming sats of a received payjoin."""


def sync_warning_text(w: SyncWarning, lang: str) -> str:
    """The sentence of a sync warning in ``lang``."""
    amount = "" if w.amount is None else fmt_number(w.amount, lang)
    return message(f"sync_{w.kind.value}", lang, txid=w.txid, amount=amount)


@dataclass(frozen=True)
class Converted:
    """The wallet built from the chain, with the coinjoin candidates and the warnings
    for the user."""

    wallet: Wallet
    candidates: tuple[str, ...]
    """Every transaction with a coinjoin shape, confirmed or not."""
    warnings: tuple[SyncWarning, ...] = field(default_factory=tuple)


def coin_id(txid: str, vout: int) -> str:
    """The id of an output in a synced wallet: ``txid:vout``."""
    return f"{txid}:{vout}"


def pending_ancestry(
    wallet: Wallet, coins: Iterable[str], pending: Iterable[str]
) -> dict[str, tuple[str, ...]]:
    """Pending coinjoin candidates in the lineage of ``coins``.

    Maps each candidate txid that created one of the coins or one of their
    own ancestors to the coins that descend from it, sorted. Until the user
    confirms or rejects it, a candidate counts as a normal transaction (the
    pessimistic reading), so the verdict on these coins may change once the
    user decides.
    """
    waiting = set(pending)
    if not waiting:
        return {}
    graph = AncestryGraph(wallet)
    found: dict[str, set[str]] = {}
    for coin in coins:
        for c in graph.lineage(coin):
            txid = graph.created_by(c).id
            if txid in waiting:
                found.setdefault(txid, set()).add(coin)
    return {txid: tuple(sorted(found[txid])) for txid in sorted(found)}


def order(txs: Iterable[ChainTx]) -> list[ChainTx]:
    """Chain order: by height (unconfirmed last), parents before children."""
    pending = sorted(
        txs,
        key=lambda t: (t.height is None, t.height or 0, t.seen, t.txid),
    )
    done: set[str] = set()
    known = {t.txid for t in pending}
    result: list[ChainTx] = []
    while pending:
        for i, tx in enumerate(pending):
            parents = {inp.txid for inp in tx.inputs} & known
            if parents <= done:
                result.append(tx)
                done.add(tx.txid)
                del pending[i]
                break
        else:  # a cycle cannot happen on a real chain
            raise ValueError("transactions spend each other in a cycle")
    return result


def looks_like_coinjoin(tx: ChainTx, own_coins: Iterable[str] | set[str]) -> bool:
    own = set(own_coins)
    own_in = sum(1 for i in tx.inputs if i.ref in own)
    foreign_in = len(tx.inputs) - own_in
    if own_in < MIN_OWN_INPUTS or foreign_in < MIN_FOREIGN_INPUTS:
        return False
    counts = Counter(o.amount for o in tx.outputs)
    return any(o.own and counts[o.amount] >= MIN_EQUAL_OUTPUTS for o in tx.outputs)


def round_info(
    tx: ChainTx,
    own_coins: set[str],
    earlier_rounds: Mapping[str, tuple[ChainTx, RoundInfo]],
    coordinator: str | None = None,
) -> RoundInfo:
    counts = Counter(o.amount for o in tx.outputs)
    k = {a: n for a, n in sorted(counts.items()) if n >= MIN_EQUAL_OUTPUTS}
    foreign = [i for i in tx.inputs if i.ref not in own_coins]
    foreign_from: dict[str, dict[int, int]] = {}
    for inp in foreign:
        if inp.txid not in earlier_rounds:
            continue
        prev, prev_round = earlier_rounds[inp.txid]
        out = next((o for o in prev.outputs if o.vout == inp.vout), None)
        if out is None or out.own or out.amount not in prev_round.k:
            continue
        per = foreign_from.setdefault(inp.txid, {})
        per[out.amount] = per.get(out.amount, 0) + 1
    return RoundInfo(
        k=k,
        foreign_inputs=len(foreign),
        coordinator=coordinator,
        foreign_from=foreign_from,
    )


def convert(
    chain: Iterable[ChainTx],
    *,
    confirmed: Mapping[str, str | None] | None = None,
    rejected: Iterable[str] = (),
    founders: Mapping[str, Founder] | None = None,
    labelled: Mapping[str, str] | None = None,
    settings: Settings | None = None,
    tip_height: int | None = None,
) -> Converted:
    """Build the wallet from the chain.

    ``confirmed`` maps the txid of each coinjoin the user confirmed to its
    coordinator (or ``None``); ``rejected`` holds the candidates the user said
    are not coinjoins, which stay normal without a warning. ``labelled``
    carries over the founder of each receive coin (``txid:vout`` -> founder
    id) from the previous sync.
    """
    confirmed = confirmed or {}
    rejected = set(rejected)
    labelled = labelled or {}
    own_coins: set[str] = set()
    own_amounts: dict[str, int] = {}
    rounds: dict[str, tuple[ChainTx, RoundInfo]] = {}
    candidates: list[str] = []
    warnings: list[SyncWarning] = []
    txs: list[Tx] = []
    for ctx in order(chain):
        own_inputs = tuple(i.ref for i in ctx.inputs if i.ref in own_coins)
        own_outputs = [o for o in ctx.outputs if o.own]
        foreign_in = len(ctx.inputs) - len(own_inputs)
        incoming: Incoming | None = None
        payjoin = False
        if not own_inputs:
            ttype, outputs, rnd = TxType.RECEIVE, own_outputs, None
        elif looks_like_coinjoin(ctx, own_coins):
            candidates.append(ctx.txid)
            rnd = round_info(ctx, own_coins, rounds, confirmed.get(ctx.txid))
            if ctx.txid in confirmed:
                ttype, outputs = TxType.COINJOIN, own_outputs
                rounds[ctx.txid] = (ctx, rnd)
            elif ctx.txid in rejected:
                payjoin = True
            else:
                ttype, outputs, rnd = TxType.NORMAL, own_outputs, None
                warnings.append(SyncWarning(SyncWarningKind.PENDING_COINJOIN, ctx.txid))
        elif foreign_in:
            payjoin = True
        else:
            ttype, outputs, rnd = TxType.NORMAL, list(ctx.outputs), None
        if payjoin:
            ttype, rnd = TxType.PAYJOIN, None
            balance = sum(o.amount for o in own_outputs) - sum(
                own_amounts[i] for i in own_inputs
            )
            if balance > 0:
                outputs = own_outputs
                incoming = Incoming(balance, labelled.get(payjoin_root(ctx.txid)))
                if incoming.founder is None:
                    warnings.append(
                        SyncWarning(SyncWarningKind.PAYJOIN_RECEIVED, ctx.txid, balance)
                    )
            else:
                outputs = list(ctx.outputs)
                if ctx.txid not in rejected:  # the user already reviewed it
                    warnings.append(SyncWarning(SyncWarningKind.PAYJOIN_SENT, ctx.txid))
        txs.append(
            Tx(
                id=ctx.txid,
                type=ttype,
                inputs=own_inputs,
                outputs=tuple(
                    _output(ctx.txid, o, labelled if ttype is TxType.RECEIVE else {})
                    for o in outputs
                ),
                height=ctx.height,
                round=rnd,
                incoming=incoming,
            )
        )
        for o in own_outputs:
            own_coins.add(coin_id(ctx.txid, o.vout))
            own_amounts[coin_id(ctx.txid, o.vout)] = o.amount
    wallet = Wallet(
        founders=dict(founders or {}),
        transactions=tuple(txs),
        settings=settings or Settings(),
        tip_height=tip_height,
        pending_coinjoins=frozenset(
            t for t in candidates if t not in confirmed and t not in rejected
        ),
    )
    return Converted(
        wallet=wallet, candidates=tuple(candidates), warnings=tuple(warnings)
    )


def _output(txid: str, out: ChainOutput, labelled: Mapping[str, str]) -> Output:
    cid = coin_id(txid, out.vout)
    return Output(
        id=cid,
        amount=out.amount,
        own=out.own,
        founder=labelled.get(cid) if out.own else None,
        address=out.address,
        vout=out.vout,
    )


def founders_of(wallet: Wallet) -> dict[str, str]:
    """Founder of every labelled receive coin and of every labelled payjoin
    root (``txid:payjoin``), to carry over to the next sync."""
    found = {
        o.id: o.founder
        for tx in wallet.transactions
        if tx.type is TxType.RECEIVE
        for o in tx.outputs
        if o.founder is not None
    }
    found |= {
        payjoin_root(tx.id): tx.incoming.founder
        for tx in wallet.transactions
        if tx.incoming is not None and tx.incoming.founder is not None
    }
    return found
