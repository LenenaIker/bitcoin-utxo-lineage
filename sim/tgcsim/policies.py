"""The two policies compared with the same target.

"Wasabi alone" follows Wasabi 2.8.5 (``CoinJoinCoinSelector``: non-private
coins first, at most one red coin with isolation, private coins only to fill
the input target; payments with the best-scored coins first; change mostly
in Taproot, ``change_script``) and makes the
user's errors. "Wasabi with TheGreyCow" lives the same impulses, but every
action goes through TheGreyCow first: exclusions for the round, the Selector
for payments, the verdict for consolidations and the pockets for the
collector.
"""

from __future__ import annotations

from tgcsim import coordinator
from tgcsim.world import Policy, World
from thegreycow.core import (
    BUILTIN_PROFILES,
    WAIT,
    CutKind,
    ExclusionAdvice,
    Profile,
    SelectionError,
    SpendRequest,
    Verdict,
    custom_profile,
    evaluate_spend,
    exclusions,
    plan_cuts,
    pockets,
    select_coins,
)


def _isolate(w: World, coins: list[str]) -> list[str]:
    """Keep every non-red coin and a single red one, chosen at random."""
    reds = [c for c in coins if w.red(c)]
    keep = [c for c in coins if not w.red(c)]
    if reds:
        keep.append(w.rng.choice(reds))
    w.rng.shuffle(keep)
    return keep


class WasabiAlone(Policy):
    name = "wasabi"

    def round_inputs(self, w: World) -> list[str] | None:
        candidates = [c for c in w.unspent() if w.mixable(c)]
        open_ = [c for c in candidates if not w.wasabi_private(c)]
        if not open_:
            return None
        w.rng.shuffle(open_)
        isolate = w.sc.wasabi_isolation
        if isolate and w.rng.random() < w.sc.group_probability:
            isolate = False
            w.log.group_errors += 1
        allowed = _isolate(w, open_) if isolate else open_
        n = coordinator.input_target(w.rng, w.sc)
        chosen = allowed[:n]
        if len(chosen) < n:
            private = [c for c in candidates if w.wasabi_private(c)]
            w.rng.shuffle(private)
            chosen += private[: n - len(chosen)]
        return chosen

    def payment_coins(
        self, w: World, amount: int, destination: str, toxic: bool
    ) -> list[str] | None:
        coins = sorted(w.unspent(), key=lambda c: (-w.wasabi(c), -w.amount(c)))
        chosen: list[str] = []
        total = 0
        for coin in coins:
            if total >= amount + coordinator.spend_fee(len(chosen), 2, w.sc.feerate):
                break
            chosen.append(coin)
            total += w.amount(coin)
        if total < amount + coordinator.spend_fee(len(chosen), 1, w.sc.feerate):
            return []
        if toxic:
            unmixed = [
                c for c in w.unspent() if c not in chosen and not w.wasabi_private(c)
            ]
            if unmixed:
                chosen.append(w.rng.choice(unmixed))
        return chosen

    def consolidation(self, w: World, coin: str) -> list[str] | None:
        others = [c for c in w.mixed_unspent() if c != coin]
        if not others:
            return None
        w.rng.shuffle(others)
        return [coin, *others[: w.rng.randint(1, 3)]]

    def collection(self, w: World) -> list[list[str]]:
        coins = [c for c in w.mixed_unspent() if w.wasabi_private(c)]
        return [coins] if coins else []

    def change_script(self, w: World, payment_script: str) -> str:
        """Wasabi 2.8.5 does not look at the payment: the first clean
        internal key, Taproot most of the time."""
        taproot = w.script_rng.random() < w.sc.wasabi_taproot_change
        return "p2tr" if taproot else "p2wpkh"


class WithTheGreyCow(Policy):
    name = "tgc"

    def _immature(self, w: World, coin: str) -> bool:
        return w.engine().maturity(coin).rounds_left != 0

    def round_inputs(self, w: World) -> list[str] | None:
        # A coin too small for an output on its own may still go with
        # another candidate; the round fails (and the coin waits) when the
        # chosen ones make no output.
        pool = [c for c in w.unspent() if self._immature(w, c)]
        if not pool:
            return None
        advice = exclusions(w.wallet, w.profile, coins=pool, height=w.height)
        keep = list(self._allowed(advice))
        if not keep:
            return None
        w.rng.shuffle(keep)
        allowed = _isolate(w, keep) if w.sc.wasabi_isolation else keep
        return allowed[: coordinator.input_target(w.rng, w.sc)]

    def _allowed(self, advice: ExclusionAdvice) -> tuple[str, ...]:
        return advice.keep_soft

    def payment_coins(
        self, w: World, amount: int, destination: str, toxic: bool
    ) -> list[str] | None:
        # Without the coins to cover it, the payment is unfunded, as with
        # Wasabi, not blocked.
        coins = w.unspent()
        total = sum(w.amount(c) for c in coins)
        if total < amount + coordinator.spend_fee(len(coins), 1, w.sc.feerate):
            return []
        request = SpendRequest(amount=amount, feerate=w.sc.feerate)
        try:
            selection = select_coins(w.wallet, w.profile, request, seed=w.seed)
        except SelectionError:
            return None
        if not selection.proposals:
            return None
        return list(selection.proposals[0].coins)

    def _clean(self, w: World, coins: list[str]) -> bool:
        report = evaluate_spend(w.wallet, coins, w.profile, engine=w.engine())
        return report.verdict <= Verdict.INFO

    def consolidation(self, w: World, coin: str) -> list[str] | None:
        others = [c for c in w.mixed_unspent() if c != coin]
        w.rng.shuffle(others)
        wanted = w.rng.randint(1, 3)
        chosen = [coin]
        for other in others:
            if len(chosen) > wanted:
                break
            if self._clean(w, [*chosen, other]):
                chosen.append(other)
        if len(chosen) == 1:
            if others:
                w.log.consolidations_avoided += 1
            return None
        return chosen

    def collection(self, w: World) -> list[list[str]]:
        mixed = set(w.mixed_unspent())
        if not mixed:
            return []
        found = pockets(w.wallet, w.profile, w.sc.feerate)
        out = []
        for pocket in found.pockets:
            coins = [c for c in pocket.coins if c in mixed]
            if coins:
                out.append(coins)
        return out


class TheGreyCowWasabiStop(WithTheGreyCow):
    """TheGreyCow with Wasabi's stopping rule: a coin stops remixing at
    Wasabi's score, not at TheGreyCow's anonset. Everything else (exclusions,
    Selector, consolidation advice, pockets) is TheGreyCow's. It separates
    the saving of classifying coins from the cost of a prudent anonset, at
    the same privacy by Wasabi's measure."""

    name = "tgc_ws"

    def _immature(self, w: World, coin: str) -> bool:
        return not w.wasabi_private(coin)

    def _allowed(self, advice: ExclusionAdvice) -> tuple[str, ...]:
        # TheGreyCow's maturity advice does not apply: the pool already holds
        # only what Wasabi does not call private. The wait of a lone coin
        # does.
        waiting = {e.coin for e in advice.excluded if e.rule == WAIT}
        return tuple(c for c in advice.keep if c not in waiting)


class _Cuts:
    """Mixin: when the Selector blocks a payment, follow the core's plan of a
    trail cut (``plan_cuts``, Fedimint with its default fee) and pay later
    with what comes back (measure 4 of the presentation)."""

    name: str
    base: str

    @property
    def stream(self) -> str:
        return self.base

    def cut_for(self, w: World, amount: int) -> bool:
        plans = plan_cuts(w.wallet, w.profile, amount, w.sc.feerate, CutKind.FEDIMINT)
        if not plans:
            # No group can pay it alone: only merging groups would.
            w.log.payments_no_cut += 1
            return False
        w.cut(plans[0].legs, plans[0].kind)
        return True


class WithTheGreyCowCuts(_Cuts, WithTheGreyCow):
    name = "tgc_cut"
    base = "tgc"


class TheGreyCowWasabiStopCuts(_Cuts, TheGreyCowWasabiStop):
    name = "tgc_ws_cut"
    base = "tgc_ws"


POLICIES: dict[str, Policy] = {
    p.name: p
    for p in (
        WasabiAlone(),
        WithTheGreyCow(),
        TheGreyCowWasabiStop(),
        WithTheGreyCowCuts(),
        TheGreyCowWasabiStopCuts(),
    )
}
MAIN_POLICIES = ("wasabi", "tgc")
"""The two main policies; ``tgc_ws`` runs where asked."""


def profile_for(target: int, policy: str = "tgc") -> Profile:
    """TheGreyCow's profile for each target: Ahorro for 5, Ahorro with A_min 10
    for 10, Estandar for 20. For ``tgc_ws`` R3 is off: its coins are mature by
    Wasabi's score, so TheGreyCow's maturity must not block spending them."""
    if target == 5:
        base = BUILTIN_PROFILES["economy"]
    elif target == 20:
        base = BUILTIN_PROFILES["standard"]
    else:
        base = custom_profile(
            f"economy-{target}", BUILTIN_PROFILES["economy"], {"a_min": target}
        )
    if policy in ("tgc_ws", "tgc_ws_cut"):
        return custom_profile(f"{base.name}-ws", base, {"r3_enabled": False})
    return base
