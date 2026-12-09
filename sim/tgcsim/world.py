"""One wallet for a year: the daily loop and what it records."""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from tgcsim import coordinator
from tgcsim.behavior import (
    Deposit,
    Destination,
    Payment,
    Year,
    consolidation_delay,
    draw_year,
)
from tgcsim.scenario import Scenario
from thegreycow.core import (
    AncestryGraph,
    AnonsetEngine,
    Cut,
    CutKind,
    CutLeg,
    EditError,
    Founder,
    FounderClass,
    Profile,
    Tx,
    TxType,
    Wallet,
    add_consolidation,
    add_deposit,
    add_payment,
    payee_founder,
)

PAYEE_CLASS = {
    Destination.KYC.value: FounderClass.KYC,
    Destination.SHOP.value: FounderClass.ID,
    Destination.P2P.value: FounderClass.P2P_TRACE,
}
"""What the simulated user declares for each destination [assumed]."""

CUT_SERVICE = "cut-service"
"""Address of the service a cut pays (Fedimint by default)."""
CUT_GIVE_UP_DAYS = 60
"""A payment still blocked this long after its cut is given up [assumed]."""

BLOCKS_PER_DAY = 144
SEMI_PRIVATE_THRESHOLD = 2
"""Wasabi 2.8.5 ``Constants.SemiPrivateThreshold``: below it a coin is red."""


@dataclass
class Log:
    rounds: int = 0
    fee_rounds: int = 0
    fee_payments: int = 0
    fee_other: int = 0
    payments_done: int = 0
    payments_blocked: int = 0
    """TheGreyCow found no combination that does not block."""
    payments_unfunded: int = 0
    """Not enough coins (both policies)."""
    consolidations: int = 0
    consolidations_avoided: int = 0
    """The user wanted to consolidate and TheGreyCow advised against it."""
    collector_txs: int = 0
    group_errors: int = 0
    """Rounds that ignored the red-coin isolation."""
    cuts: int = 0
    """Trail cuts made for a blocked payment."""
    cut_coins: int = 0
    fee_cut_mining: int = 0
    fee_cut_service: int = 0
    payments_no_cut: int = 0
    """Blocked payments for which the core finds no cut: no group can pay
    them alone."""
    payments_after_cut: int = 0
    """Blocked payments made later with what came back from a cut."""
    payments_cut_failed: int = 0
    """Blocked payments still not made ``CUT_GIVE_UP_DAYS`` after the cut."""
    payment_waits: list[int] = field(default_factory=list)
    """Days each payment made after a cut waited."""


@dataclass
class World:
    sc: Scenario
    profile: Profile
    """TheGreyCow's profile for the target (used by its policy only)."""
    seed: int
    rng: random.Random
    wallet: Wallet = field(default_factory=lambda: Wallet(founders={}, transactions=()))
    day: int = 0
    height: int = 0
    """Block height of the moment: 144 a day, 6 per round."""
    tx_day: dict[str, int] = field(default_factory=dict)
    first_depth: dict[str, int] = field(default_factory=dict)
    """Coins of the first deposit and how many coinjoins they went through:
    Wasabi asks for two before calling them private (PoPETs, note 5)."""
    pending: defaultdict[int, list[str]] = field(
        default_factory=lambda: defaultdict(list)
    )
    """Day -> mixed coins the user will want to consolidate that day."""
    log: Log = field(default_factory=Log)
    scripts: dict[str, tuple[str, str]] = field(default_factory=dict)
    """Payment tx -> (payment script type, change script type), "p2tr" or
    "p2wpkh"; the analyst sees both on chain."""
    script_rng: random.Random = field(default_factory=random.Random)
    """Draws Wasabi's change type, apart from ``rng``."""
    cut_rng: random.Random = field(default_factory=random.Random)
    """Draws when and how a cut comes back, apart from ``rng``."""
    returns: defaultdict[int, list[tuple[str, int]]] = field(
        default_factory=lambda: defaultdict(list)
    )
    """Day -> (cut id, amount) of each return arriving that morning."""
    waiting: list[tuple[Payment, int]] = field(default_factory=list)
    """Blocked payments waiting for a cut to come back, with the day they
    were blocked."""
    _engine: tuple[int, AnonsetEngine] | None = None

    # Queries

    def engine(self) -> AnonsetEngine:
        n = len(self.wallet.transactions)
        if self._engine is None or self._engine[0] != n:
            graph = AncestryGraph(self.wallet)
            self._engine = (n, AnonsetEngine(graph, self.profile))
        return self._engine[1]

    def wasabi(self, coin: str) -> float:
        return self.engine().wasabi_anonset(coin)

    def amount(self, coin: str) -> int:
        return self.wallet.outputs()[coin][1].amount

    def unspent(self) -> list[str]:
        return self.wallet.unspent()

    def is_equal_output(self, coin: str) -> bool:
        tx, out = self.wallet.outputs()[coin]
        return tx.round is not None and out.amount in tx.round.k

    def wasabi_private(self, coin: str) -> bool:
        if self.first_depth.get(coin, 2) < 2:
            return False
        return self.wasabi(coin) >= self.sc.target

    def red(self, coin: str) -> bool:
        return self.wasabi(coin) < SEMI_PRIVATE_THRESHOLD

    def mixable(self, coin: str) -> bool:
        return coordinator.mixable(self.amount(coin), self.sc)

    def mixed_unspent(self) -> list[str]:
        return [c for c in self.unspent() if self.is_equal_output(c)]

    # Changes

    def _record(self, wallet: Wallet, tx_id: str) -> None:
        # Every transaction confirms in the block of the moment, so that the
        # wait of a lone coin can count blocks.
        txs = tuple(
            replace(tx, height=self.height) if tx.id == tx_id else tx
            for tx in wallet.transactions
        )
        self.wallet = replace(wallet, transactions=txs)
        self.tx_day[tx_id] = self.day

    def deposit(self, amount: int, cls: str) -> None:
        empty = not self.wallet.transactions
        provider = "exchange" if cls == FounderClass.KYC.value else None
        edit = add_deposit(self.wallet, amount, FounderClass(cls), provider)
        self._record(edit.wallet, edit.tx)
        if empty:
            self.first_depth[edit.outputs[0]] = 0

    def mix(self, inputs: Sequence[str], denoms: Sequence[int]) -> bool:
        tx_id = _next_id(self.wallet, "cj")
        tx = coordinator.make_round(
            self.wallet, tx_id, inputs, self.rng, self.sc, denoms
        )
        if tx is None:
            return False
        self.record_round(tx)
        return True

    def record_round(self, tx: Tx) -> None:
        """Adds a coinjoin of this wallet's coins, built here or by a shared
        coordinator (``adoption``)."""
        inputs = tx.inputs
        wallet = replace(self.wallet, transactions=(*self.wallet.transactions, tx))
        self._record(wallet, tx.id)
        self.log.rounds += 1
        total_in = sum(self.amount(c) for c in inputs)
        self.log.fee_rounds += total_in - sum(o.amount for o in tx.outputs)
        depths = [self.first_depth[c] for c in inputs if c in self.first_depth]
        for out in tx.outputs:
            if depths:
                self.first_depth[out.id] = max(depths) + 1
            assert tx.round is not None
            if out.amount in tx.round.k and (
                self.rng.random() < self.sc.consolidate_probability
            ):
                when = self.day + consolidation_delay(self.rng, self.sc)
                self.pending[when].append(out.id)

    def pay(
        self,
        coins: Sequence[str],
        amount: int,
        destination: str,
        payment_script: str = "p2wpkh",
        change_script: str = "p2wpkh",
    ) -> bool:
        total = sum(self.amount(c) for c in coins)
        fee = coordinator.spend_fee(len(coins), 2, self.sc.feerate)
        if total - amount - fee < self.sc.min_output:
            fee = total - amount  # no change: the rest goes to the miners
        if fee < coordinator.spend_fee(len(coins), 1, self.sc.feerate):
            return False
        try:
            edit = add_payment(self.wallet, coins, amount, fee=fee, address=destination)
        except EditError:
            return False
        wallet = edit.wallet
        cls = PAYEE_CLASS.get(destination)
        if self.sc.payee_class is not None:
            cls = FounderClass(self.sc.payee_class)
        if self.sc.declare_payees and cls is not None:
            pid = payee_founder(edit.tx)
            founders = {**wallet.founders, pid: Founder(pid, cls, note="payee")}
            wallet = replace(wallet, founders=founders)
        self._record(wallet, edit.tx)
        self.log.fee_payments += fee
        self.scripts[edit.tx] = (payment_script, change_script)
        return True

    def consolidate(self, coins: Sequence[str]) -> None:
        fee = coordinator.spend_fee(len(coins), 1, self.sc.feerate)
        edit = add_consolidation(self.wallet, coins, fee=fee)
        self._record(edit.wallet, edit.tx)
        self.log.fee_other += fee
        self.log.consolidations += 1

    def send_to_self(self, coins: Sequence[str]) -> None:
        total = sum(self.amount(c) for c in coins)
        fee = coordinator.spend_fee(len(coins), 1, self.sc.feerate)
        edit = add_payment(
            self.wallet, coins, total - fee, fee=fee, address=Destination.SELF.value
        )
        self._record(edit.wallet, edit.tx)
        self.log.fee_other += fee
        self.log.collector_txs += 1

    def cut(self, legs: Sequence[CutLeg], kind: CutKind) -> None:
        """Send each coin whole to the service and draw its return: two
        deposits of what comes back, split 30-70 % at random, between 7 and
        14 days after (at least the strong cut's wait of 1008 blocks)
        [assumed]."""
        cut_id = f"c{len(self.wallet.cuts) + 1}"
        for leg in legs:
            edit = add_payment(
                self.wallet,
                [leg.coin],
                leg.amount - leg.mining,
                fee=leg.mining,
                address=CUT_SERVICE,
            )
            self._record(edit.wallet, edit.tx)
            self.log.fee_cut_mining += leg.mining
            self.log.fee_cut_service += leg.service
        cut = Cut(cut_id, kind, sent=tuple(leg.coin for leg in legs))
        self.wallet = replace(self.wallet, cuts=(*self.wallet.cuts, cut))
        back = sum(leg.back for leg in legs)
        share = self.cut_rng.uniform(0.3, 0.7)
        first = round(back * share)
        when = self.day + self.cut_rng.randint(7, 14)
        self.returns[when] += [(cut_id, first), (cut_id, back - first)]
        self.log.cuts += 1
        self.log.cut_coins += len(legs)

    def cut_return(self, cut_id: str, amount: int) -> None:
        edit = add_deposit(self.wallet, amount, None)
        coin = edit.outputs[0]
        cuts = tuple(
            replace(c, returns=(*c.returns, coin)) if c.id == cut_id else c
            for c in edit.wallet.cuts
        )
        self._record(replace(edit.wallet, cuts=cuts), edit.tx)


class Policy:
    """What the user does at each decision. Subclasses in ``policies``."""

    name = "policy"

    @property
    def stream(self) -> str:
        """Name of its random streams: a variant that only adds cuts shares
        them with its base, so both live the same rounds until a cut."""
        return self.name

    def round_inputs(self, w: World) -> list[str] | None:
        raise NotImplementedError

    def payment_coins(
        self, w: World, amount: int, destination: str, toxic: bool
    ) -> list[str] | None:
        """None when the policy refuses to pay; [] when it cannot."""
        raise NotImplementedError

    def consolidation(self, w: World, coin: str) -> list[str] | None:
        raise NotImplementedError

    def collection(self, w: World) -> list[list[str]]:
        raise NotImplementedError

    def change_script(self, w: World, payment_script: str) -> str:
        """Script type of the change of a payment."""
        return payment_script

    def cut_for(self, w: World, amount: int) -> bool:
        """Make a trail cut so that a blocked payment of ``amount`` can be
        made later; False when the policy makes no cuts or finds none."""
        return False


@dataclass(frozen=True)
class Run:
    world: World
    year: Year
    policy: str


def simulate(sc: Scenario, policy: Policy, profile: Profile, seed: int) -> Run:
    year = draw_year(sc, seed)
    w = new_world(sc, policy, profile, seed)
    denoms = coordinator.standard_denominations(sc.min_output)
    days = Days(year)
    for day in range(sc.weeks * 7):
        days.morning(w, day)
        for r in range(sc.rounds_per_day):
            w.height = day * BLOCKS_PER_DAY + r * BLOCKS_PER_DAY // sc.rounds_per_day
            inputs = policy.round_inputs(w)
            if not inputs or not w.mix(inputs, denoms):
                break
        days.evening(w, policy, day)
    return Run(w, year, policy.name)


def new_world(sc: Scenario, policy: Policy, profile: Profile, seed: int) -> World:
    w = World(sc, profile, seed, random.Random(f"{policy.stream}-{seed}"))
    w.script_rng = random.Random(f"change-{policy.stream}-{seed}")
    w.cut_rng = random.Random(f"cut-{policy.stream}-{seed}")
    return w


class Days:
    """A wallet's year split around its rounds: deposits in the morning;
    consolidations, payments and the collector in the evening."""

    def __init__(self, year: Year) -> None:
        self.year = year
        self.deposits: defaultdict[int, list[Deposit]] = defaultdict(list)
        for d in year.deposits:
            self.deposits[d.day].append(d)
        self.payments: defaultdict[int, list[Payment]] = defaultdict(list)
        for p in year.payments:
            self.payments[p.day].append(p)

    def morning(self, w: World, day: int) -> None:
        w.day = day
        w.height = day * BLOCKS_PER_DAY
        for d in self.deposits.get(day, []):
            w.deposit(d.amount, d.cls)
        for cut_id, amount in w.returns.pop(day, []):
            w.cut_return(cut_id, amount)

    def evening(self, w: World, policy: Policy, day: int) -> None:
        w.height = (day + 1) * BLOCKS_PER_DAY - 1
        for coin in w.pending.pop(day, []):
            if coin not in set(w.unspent()):
                continue
            coins = policy.consolidation(w, coin)
            if coins:
                w.consolidate(coins)
        still: list[tuple[Payment, int]] = []
        for p, since in w.waiting:
            if _make(w, policy, p) is True:
                w.log.payments_after_cut += 1
                w.log.payment_waits.append(day - since)
            elif day - since >= CUT_GIVE_UP_DAYS:
                w.log.payments_cut_failed += 1
            else:
                still.append((p, since))
        w.waiting = still
        for p in self.payments.get(day, []):
            made = _make(w, policy, p)
            if made is None:
                w.log.payments_blocked += 1
                if policy.cut_for(w, p.amount):
                    w.waiting.append((p, day))
            elif not made:
                w.log.payments_unfunded += 1
            else:
                w.log.payments_done += 1
        if day % 7 == 6 and day // 7 in self.year.collector_weeks:
            for coins in policy.collection(w):
                w.send_to_self(coins)


def _make(w: World, policy: Policy, p: Payment) -> bool | None:
    """Pay ``p``: True when made, None when the policy blocks it, False when
    the coins do not cover it."""
    chosen = policy.payment_coins(w, p.amount, p.destination.value, p.toxic)
    if chosen is None:
        return None
    pay_script = "p2tr" if p.taproot else "p2wpkh"
    return bool(chosen) and w.pay(
        chosen,
        p.amount,
        p.destination.value,
        pay_script,
        policy.change_script(w, pay_script),
    )


def _next_id(wallet: Wallet, prefix: str) -> str:
    taken = {tx.id for tx in wallet.transactions}
    n = sum(1 for tx in wallet.transactions if tx.type is TxType.COINJOIN) + 1
    while f"{prefix}{n}" in taken:
        n += 1
    return f"{prefix}{n}"


def created_by(wallet: Wallet) -> dict[str, Tx]:
    return {out.id: tx for tx in wallet.transactions for out in tx.outputs}
