"""What a run measures, always with Wasabi's score or the independent
analyst, never with TheGreyCow's own anonset.

The figures of the presentation are measured by ``video`` and ``chain``.
"""

from __future__ import annotations

from typing import Any

from tgcsim import coordinator
from tgcsim.analyst import GROUP_OF, analyse
from tgcsim.world import PAYEE_CLASS, Run
from thegreycow.core import AncestryGraph, AnonsetEngine, FounderClass, Tx, TxType

WINDOWS = (1, 7, 31, 365)
"""Days, as in ESORICS 2025 (A_d)."""

TRACE = {"cash": 0, "P2P": 1, "KYC": 2}
"""How traced each group of the ground truth is."""

PAYEE_GROUP = {
    FounderClass.KYC: "KYC",
    FounderClass.ID: "KYC",
    FounderClass.P2P_TRACE: "P2P",
    FounderClass.F2F_ANON: "cash",
}
"""Group of whoever received a payment. A shop that knows a name counts with
the exchanges: both know who the user is."""


def true_groups(run: Run) -> dict[str, frozenset[str]]:
    """Ground truth: the groups each coin belongs to, from what happened in
    the simulation and never from TheGreyCow's model or the user's labels.

    A deposit has its own group. Merges and rounds carry the union of their
    inputs. The change of a payment also has the recipient's group, which saw
    its inputs and their owner: what the inputs had that is less traced than
    the recipient tells it nothing new and is dropped."""
    wallet = run.world.wallet
    sc = run.world.sc
    groups: dict[str, frozenset[str]] = {}
    for tx in wallet.transactions:
        if tx.type is TxType.RECEIVE:
            for o in tx.outputs:
                if o.own and o.founder is not None:
                    cls = wallet.founders[o.founder].cls
                    groups[o.id] = frozenset({GROUP_OF.get(cls, cls.value)})
            continue
        inherited = frozenset().union(*(groups.get(i, frozenset()) for i in tx.inputs))
        if tx.type is TxType.NORMAL:
            payee = _payee_group(tx, sc.payee_class)
            if payee is not None:
                level = TRACE[payee]
                kept = {g for g in inherited if TRACE.get(g, level) >= level}
                inherited = frozenset({payee, *kept})
        for o in tx.outputs:
            if o.own:
                groups[o.id] = inherited
    return groups


def _payee_group(tx: Tx, payee_class: str | None) -> str | None:
    """Group of the recipient of a payment; None for anything else
    (consolidations, the collector's sends to the user's other wallet)."""
    for o in tx.outputs:
        if not o.own and o.address in PAYEE_CLASS:
            cls = PAYEE_CLASS[o.address]
            if payee_class is not None:
                cls = FounderClass(payee_class)
            return PAYEE_GROUP.get(cls, cls.value)
    return None


def measure(run: Run) -> dict[str, Any]:
    w = run.world
    wallet = w.wallet
    sc = w.sc
    engine = AnonsetEngine(AncestryGraph(wallet), w.profile)
    created = {o.id: tx for tx in wallet.transactions for o in tx.outputs}
    spent_by = wallet.spent_by()
    unspent = set(wallet.unspent())
    amount = {o.id: o.amount for tx in wallet.transactions for o in tx.outputs}

    groups = true_groups(run)

    def equal_output(coin: str) -> bool:
        tx = created[coin]
        return tx.round is not None and amount[coin] in tx.round.k

    def at_target(coin: str) -> bool:
        return equal_output(coin) and engine.wasabi_anonset(coin) >= sc.target

    # Mixes undone: a coin at the target spent outside a round together with
    # an unmixed coin or a coin of another group.
    undone = 0
    for coin, tx in spent_by.items():
        if tx.type is TxType.COINJOIN or coin not in amount or not at_target(coin):
            continue
        others = [c for c in tx.inputs if c != coin]
        if any(not at_target(c) or groups.get(c) != groups.get(coin) for c in others):
            undone += 1

    # Cross-group merges outside a round, weighed with Wasabi's score: an
    # analyst who traces coin a back with probability 1/A(a) and coin b with
    # 1/A(b) links their groups with 1/(A(a) A(b)). Each transaction counts
    # with its most exposed pair.
    # Apart: the identified group with another one (what R1 always blocks)
    # and financial trail with untraced (what Ahorro's table leaves free).
    cross_merges = 0
    cross_link = 0.0
    kind_merges = {"kyc": 0, "trail_cash": 0}
    kind_link = {"kyc": 0.0, "trail_cash": 0.0}
    for tx in wallet.transactions:
        if tx.type is TxType.COINJOIN or tx.type is TxType.RECEIVE:
            continue
        best = 0.0
        best_kind = {"kyc": 0.0, "trail_cash": 0.0}
        for i, a in enumerate(tx.inputs):
            for b in tx.inputs[i + 1 :]:
                ga, gb = groups.get(a, frozenset()), groups.get(b, frozenset())
                if ga != gb:
                    pa = 1 / max(engine.wasabi_anonset(a), 1.0)
                    pb = 1 / max(engine.wasabi_anonset(b), 1.0)
                    best = max(best, pa * pb)
                    kind = "kyc" if "KYC" in ga | gb else "trail_cash"
                    best_kind[kind] = max(best_kind[kind], pa * pb)
        if best > 0:
            cross_merges += 1
            cross_link += best
        for kind, value in best_kind.items():
            if value > 0:
                kind_merges[kind] += 1
                kind_link[kind] += value

    # ESORICS A_d for our own equal outputs: the share consolidated (spent
    # outside a round together with another coinjoin output) within d days.
    # As in their Algorithm 1, remixed outputs stay in the denominator and
    # never count as consolidated, so a high remix rate lowers A_d.
    equal = [c for c in amount if equal_output(c)]
    final = [
        c for c in equal if not (c in spent_by and spent_by[c].type is TxType.COINJOIN)
    ]
    consolidated_on: dict[str, int] = {}
    for c in final:
        spender = spent_by.get(c)
        if spender is None:
            continue
        cj_in = sum(1 for i in spender.inputs if created[i].type is TxType.COINJOIN)
        if cj_in >= 2:
            consolidated_on[c] = w.tx_day[spender.id] - w.tx_day[created[c].id]
    row: dict[str, Any] = {}
    for d in WINDOWS:
        n = sum(1 for c in final if consolidated_on.get(c, d) < d)
        row[f"esorics_a{d}"] = n / len(equal) if equal else 0.0
    row["remix_share"] = 1 - len(final) / len(equal) if equal else 0.0
    row["final_outputs_unspent"] = (
        sum(1 for c in final if c in unspent) / len(final) if final else 0.0
    )

    exposure = analyse(wallet)
    log = w.log
    # What spending every coin left would cost, at the scenario's rate and at
    # 10 sat/vB: fragmentation is paid later.
    final_fee = {
        rate: coordinator.spend_fee(len(unspent), 1, rate) if unspent else 0
        for rate in (sc.feerate, 10.0)
    }
    row.update(
        rounds=log.rounds,
        fee_rounds=log.fee_rounds,
        fee_payments=log.fee_payments,
        fee_other=log.fee_other,
        fee_total=log.fee_rounds + log.fee_payments + log.fee_other,
        fee_final_spend=final_fee[sc.feerate],
        fee_final_spend_10=final_fee[10.0],
        fee_total_with_final=(
            log.fee_rounds + log.fee_payments + log.fee_other + final_fee[sc.feerate]
        ),
        payments_done=log.payments_done,
        payments_blocked=log.payments_blocked,
        payments_unfunded=log.payments_unfunded,
        consolidations=log.consolidations,
        consolidations_avoided=log.consolidations_avoided,
        collector_txs=log.collector_txs,
        group_errors=log.group_errors,
        undone_mixes=undone,
        coins_at_target=sum(1 for c in unspent if at_target(c)),
        sats_at_target=sum(amount[c] for c in unspent if at_target(c)),
        unspent_coins=len(unspent),
        unspent_sats=sum(amount[c] for c in unspent),
        clusters=exposure.clusters,
        cross_group_clusters=exposure.cross_group_clusters,
        cross_group_merges=cross_merges,
        cross_group_link=cross_link,
        cross_kyc_merges=kind_merges["kyc"],
        cross_kyc_link=kind_link["kyc"],
        cross_trail_cash_merges=kind_merges["trail_cash"],
        cross_trail_cash_link=kind_link["trail_cash"],
        identified_unspent_sats=exposure.identified_unspent_sats,
    )
    for group in ("KYC", "P2P", "cash"):
        total = exposure.deposits.get(group, 0)
        named = exposure.identified_deposits.get(group, 0)
        row[f"deposits_{group}"] = total
        row[f"named_{group}"] = named
    named_other = row["named_P2P"] + row["named_cash"]
    other = row["deposits_P2P"] + row["deposits_cash"]
    row["named_non_kyc_share"] = named_other / other if other else 0.0
    return row
