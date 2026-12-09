"""Small adoption run: many wallets in the same rounds.

Each wallet lives the year with its own policy: Wasabi alone
or Wasabi with TheGreyCow (``tgc_ws``). Once a day a shared coordinator
builds one round with what every wallet registers, so the anonset of an
output comes from the outputs really in the round, not from a drawn ``k``.

The measure does not use TheGreyCow's model or any group: an analyst who
sees the whole population joins coins only with certain links (inputs spent
together outside a round, and the single output of such a spend). A
participant of a round is exposed when it had two or more outputs there and
all of them end in one cluster: the analyst sees their sum and matches it to
its inputs (a generous analyst). For each equal output of a round:

- nominal anonset: outputs of its denomination in the round;
- effective anonset: 1 if its owner is exposed; else the outputs of its
  denomination whose owners are not exposed.

So one user who spends all its outputs of a round together lowers the
anonset of everyone else in that round.
"""

from __future__ import annotations

import random
import statistics
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from tgcsim import coordinator
from tgcsim.analyst import _Union
from tgcsim.behavior import draw_year
from tgcsim.policies import POLICIES, profile_for
from tgcsim.scenario import CENTRAL, Scenario
from tgcsim.world import BLOCKS_PER_DAY, Days, Policy, World, new_world
from thegreycow.core import Output, RoundInfo, Tx, TxType

ADOPTION = (0.0, 0.25, 0.5, 0.75, 1.0)
WALLETS = 50
WEEKS = 12
MIN_WALLETS = 3
"""A round with fewer wallets fails and its coins wait for the next day."""

SCENARIO = replace(CENTRAL, weeks=WEEKS, rounds_per_day=1)


@dataclass
class Member:
    world: World
    policy: Policy
    days: Days

    @property
    def tgc(self) -> bool:
        return self.policy.name != "wasabi"


@dataclass(frozen=True)
class RoundOutput:
    """An output of a shared round, with the coin id of its wallet."""

    round: int
    denomination: int
    """Its amount; for the change, 0."""
    owner: int
    coin: str

    @property
    def equal(self) -> bool:
        return self.denomination > 0


def population(
    sc: Scenario,
    wallets: int,
    adoption: float,
    seed: int,
    tgc_policy: str = "tgc_ws",
) -> list[Member]:
    """``wallets`` users; the first ``adoption`` share, after a shuffle by the
    seed, use TheGreyCow. Every user has the year of its own seed, the same
    at every adoption level (common random numbers)."""
    order = list(range(wallets))
    random.Random(f"adoption-{seed}").shuffle(order)
    with_tgc = set(order[: round(adoption * wallets)])
    members = []
    for i in range(wallets):
        name = tgc_policy if i in with_tgc else "wasabi"
        policy = POLICIES[name]
        user_seed = seed * 10_000 + i
        world = new_world(sc, policy, profile_for(sc.target, name), user_seed)
        members.append(Member(world, policy, Days(draw_year(sc, user_seed))))
    return members


def shared_round(
    members: Sequence[Member],
    registered: dict[int, list[str]],
    day: int,
    sc: Scenario,
    denoms: Sequence[int],
) -> list[RoundOutput]:
    """Builds the round of ``day`` from what each wallet registered and
    records it in every wallet. Empty when fewer than ``MIN_WALLETS`` make an
    equal output."""
    splits = {}
    for i, coins in registered.items():
        w = members[i].world
        total = sum(w.amount(c) for c in coins)
        split = coordinator.decompose(total, len(coins), sc, denoms)
        if split.equal:
            splits[i] = split
    if len(splits) < MIN_WALLETS:
        return []
    count: defaultdict[int, int] = defaultdict(int)
    for split in splits.values():
        for amount in split.equal:
            count[amount] += 1
    total_inputs = sum(len(registered[i]) for i in splits)
    tx_id = f"cj{day}"
    vout = 0
    found = []
    for i, split in splits.items():
        outs = []
        for amount in split.equal:
            outs.append(Output(f"{tx_id}:{vout}", amount, True, vout=vout))
            found.append(RoundOutput(day, amount, i, f"{tx_id}:{vout}"))
            vout += 1
        if split.change:
            outs.append(Output(f"{tx_id}:{vout}", split.change, True, vout=vout))
            found.append(RoundOutput(day, 0, i, f"{tx_id}:{vout}"))
            vout += 1
        info = RoundInfo(
            k={a: count[a] for a in set(split.equal)},
            foreign_inputs=total_inputs - len(registered[i]),
            coordinator="shared",
        )
        tx = Tx(tx_id, TxType.COINJOIN, tuple(registered[i]), tuple(outs), round=info)
        members[i].world.record_round(tx)
    return found


def run(
    adoption: float,
    seed: int,
    sc: Scenario = SCENARIO,
    wallets: int = WALLETS,
    tgc_policy: str = "tgc_ws",
) -> tuple[list[Member], list[RoundOutput]]:
    members = population(sc, wallets, adoption, seed, tgc_policy)
    denoms = coordinator.standard_denominations(sc.min_output)
    outputs: list[RoundOutput] = []
    for day in range(sc.weeks * 7):
        for m in members:
            m.days.morning(m.world, day)
        registered = {}
        for i, m in enumerate(members):
            m.world.height = day * BLOCKS_PER_DAY + BLOCKS_PER_DAY // 2
            coins = m.policy.round_inputs(m.world)
            if coins:
                registered[i] = coins
        outputs += shared_round(members, registered, day, sc, denoms)
        for m in members:
            m.days.evening(m.world, m.policy, day)
    return members, outputs


# The analyst


def clusters(members: Sequence[Member]) -> _Union:
    """Certain links only, over the whole population: the inputs of a spend
    outside a round belong to one owner, and so does its output when it has a
    single one. Coins are named ``wallet/coin``, except round outputs, whose
    ids are already unique (``cj<day>:<vout>``)."""
    uf = _Union()
    for i, m in enumerate(members):
        for tx in m.world.wallet.transactions:
            if tx.type in (TxType.RECEIVE, TxType.COINJOIN):
                continue
            coins = [global_id(i, c) for c in tx.inputs]
            if len(tx.outputs) == 1 and tx.outputs[0].own:
                coins.append(global_id(i, tx.outputs[0].id))
            uf.union(coins)
    return uf


def global_id(wallet: int, coin: str) -> str:
    return coin if coin.startswith("cj") else f"{wallet}/{coin}"


@dataclass(frozen=True)
class OutputAnonset:
    output: RoundOutput
    nominal: int
    effective: int
    exposed: bool
    """Its own owner is exposed in this round."""


def exposed(
    members: Sequence[Member], outputs: Iterable[RoundOutput]
) -> set[tuple[int, int]]:
    """(round, wallet) pairs the analyst exposes."""
    uf = clusters(members)
    held: defaultdict[tuple[int, int], list[str]] = defaultdict(list)
    for o in outputs:
        held[(o.round, o.owner)].append(o.coin)
    return {
        key
        for key, coins in held.items()
        if len(coins) >= 2 and len({uf.find(c) for c in coins}) == 1
    }


def anonsets(
    members: Sequence[Member], outputs: Sequence[RoundOutput]
) -> list[OutputAnonset]:
    out_of = exposed(members, outputs)
    by_set: defaultdict[tuple[int, int], list[RoundOutput]] = defaultdict(list)
    for o in outputs:
        if o.equal:
            by_set[(o.round, o.denomination)].append(o)
    found: list[OutputAnonset] = []
    for same in by_set.values():
        hidden = sum(1 for o in same if (o.round, o.owner) not in out_of)
        for o in same:
            mine = (o.round, o.owner) in out_of
            found.append(OutputAnonset(o, len(same), 1 if mine else hidden, mine))
    return found


def summary(
    members: Sequence[Member], outputs: Sequence[RoundOutput]
) -> dict[str, float]:
    """Means over outputs, per kind of user, and round size and fees."""
    row: dict[str, float] = {}
    sets = anonsets(members, outputs)
    for kind, wanted in (("all", None), ("wasabi", False), ("tgc", True)):
        mine = [
            a for a in sets if wanted is None or members[a.output.owner].tgc is wanted
        ]
        row[f"{kind}_outputs"] = len(mine)
        if mine:
            row[f"{kind}_nominal"] = statistics.mean(a.nominal for a in mine)
            row[f"{kind}_effective"] = statistics.mean(a.effective for a in mine)
            row[f"{kind}_exposed"] = statistics.mean(a.exposed for a in mine)
            row[f"{kind}_ratio"] = statistics.mean(
                a.effective / a.nominal for a in mine
            )
            row[f"{kind}_lost"] = statistics.mean(
                (a.nominal - a.effective) / a.nominal for a in mine
            )
    days = {o.round for o in outputs}
    equal = [o for o in outputs if o.equal]
    row["rounds"] = len(days)
    row["outputs_per_round"] = len(equal) / len(days) if days else 0.0
    row["wallets_per_round"] = (
        statistics.mean(len({o.owner for o in outputs if o.round == d}) for d in days)
        if days
        else 0.0
    )
    for kind, wanted in (("wasabi", False), ("tgc", True)):
        users = [m for m in members if m.tgc is wanted]
        if users:
            log = [m.world.log for m in users]
            row[f"{kind}_fees"] = statistics.mean(
                x.fee_rounds + x.fee_payments + x.fee_other for x in log
            )
            row[f"{kind}_consolidations"] = statistics.mean(
                x.consolidations for x in log
            )
    return row


def sweep_job(
    job: tuple[float, int, int] | tuple[float, int, int, str],
) -> dict[str, float]:
    adoption, seed, wallets, *policy = job
    tgc_policy = policy[0] if policy else "tgc_ws"
    members, outputs = run(adoption, seed, wallets=wallets, tgc_policy=tgc_policy)
    return {"adoption": adoption, "seed": seed, **summary(members, outputs)}
