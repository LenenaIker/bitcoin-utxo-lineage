"""Which coins to exclude from the next coinjoin round, and why.

TheGreyCow does not control the coinjoin client: it only says what should
not be registered, for the user to exclude it in Wasabi. Hard reasons:

- **R0**: an unlabelled coin, until it is labelled;
- **R1**: one group per round. The round goes to the most sensitive group
  that still has something to mix (identified, then financial trail, then
  untraced), unless ``group`` picks another;
- **R2**: what undoes a mix in the round (toxic change, a pre-mix ancestor,
  a coin of the same transparent cluster as the round's input). The mixed
  output stays, unless it is already mature and the other coin is not: then
  the mixed one leaves and the other gets the round.

Soft reasons (advised, not required):

- a coin already mature in the profile, since remixing it costs a fee it
  does not need. Not in a profile with ``remix_mature`` (Maximum privacy),
  where mature coins fill the round;
- the only coin left that needs the round, while it waits for another
  candidate of its group to share a round with, up to the profile's
  ``solo_wait_blocks`` since it confirmed.

Registering ``keep`` together never gives R0, R1 nor R2 in
``evaluate_coinjoin``; ``keep_soft`` is ``keep`` without the soft ones.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from thegreycow.core.model.domain import Group, Wallet, is_payee_founder
from thegreycow.core.model.genome import genome
from thegreycow.core.presentation.explain import (
    DEFAULT_LANG,
    GROUP_NAMES,
    blocks_text,
    message,
    profile_label,
)
from thegreycow.core.privacy.anonset import AnonsetEngine
from thegreycow.core.privacy.evaluate import evaluate_coinjoin
from thegreycow.core.privacy.params import Profile
from thegreycow.core.rules.findings import UndoesMix

SENSITIVITY = (Group.IDENTIFIED, Group.FINANCIAL_TRAIL, Group.UNTRACED)
"""Which group gets the round first."""
SOFT = "mature"
"""Rule name of the soft reason for a mature coin."""
WAIT = "wait"
"""Rule name of the soft reason for a coin waiting for company."""


@dataclass(frozen=True)
class Exclusion:
    """A coin to leave out of the next coinjoin round, with its rule and reason. A
    ``hard`` one is required; the others are advised."""

    coin: str
    rule: str
    """R0, R1, R2, ``mature`` or ``wait``."""
    hard: bool
    reason: str
    """One sentence, in the requested language."""


@dataclass(frozen=True)
class ExclusionAdvice:
    """What to register in the next round, for one group, and what to leave out."""

    group: Group | None
    """The group the round is for (None: no labelled coin)."""
    chosen: bool
    """True when ``group`` was given, not picked by priority."""
    keep: tuple[str, ...]
    """What can be registered together (hard reasons applied)."""
    keep_soft: tuple[str, ...]
    """``keep`` without the coins advised out by the soft reason."""
    excluded: tuple[Exclusion, ...]
    """Hard and soft, in wallet order."""

    @property
    def hard(self) -> tuple[Exclusion, ...]:
        return tuple(e for e in self.excluded if e.hard)

    @property
    def soft(self) -> tuple[Exclusion, ...]:
        return tuple(e for e in self.excluded if not e.hard)


def exclusions(
    wallet: Wallet,
    profile: Profile,
    coins: Collection[str] | None = None,
    group: Group | None = None,
    *,
    height: int | None = None,
    lang: str = DEFAULT_LANG,
) -> ExclusionAdvice:
    """``height`` is the current block height, for the wait of a lone coin;
    None takes the wallet's tip."""
    engine = AnonsetEngine.for_wallet(wallet, profile)
    unspent = wallet.unspent()
    pool = unspent if coins is None else [c for c in unspent if c in set(coins)]
    out: dict[str, Exclusion] = {}
    groups: dict[str, Group] = {}
    mature: dict[str, bool] = {}
    for coin in pool:
        gen = genome(wallet, coin, profile, engine=engine, lang=lang)
        if gen.group is None:
            roots = engine.graph.unlabelled_roots(coin)
            if roots and all(is_payee_founder(r) for r in roots):
                txids = ", ".join(sorted(r.rpartition(":")[0] for r in roots))
                text = message("excl_r0_payee", lang, coin=coin, txids=txids)
            else:
                text = message("excl_r0", lang, coin=coin)
            out[coin] = Exclusion(coin, "R0", True, text)
            continue
        alone = evaluate_coinjoin(wallet, [coin], profile, engine=engine, lang=lang)
        if "R1" in alone.rules:
            # Its own ancestry already joins two groups: it taints any round.
            text = message("excl_r1_alone", lang, coin=coin)
            out[coin] = Exclusion(coin, "R1", True, text)
            continue
        groups[coin] = gen.group
        mature[coin] = gen.rounds_left == 0

    target, chosen = _pick_group(wallet, groups, mature, group)
    for coin, g in groups.items():
        if g is not target:
            out[coin] = Exclusion(
                coin,
                "R1",
                True,
                message(
                    "excl_r1",
                    lang,
                    coin=coin,
                    group=GROUP_NAMES[g][lang],
                    target="" if target is None else GROUP_NAMES[target][lang],
                ),
            )

    keep = [c for c in pool if c not in out]
    while len(keep) > 1:
        report = evaluate_coinjoin(wallet, keep, profile, engine=engine, lang=lang)
        links = [f.data for f in report.findings if isinstance(f.data, UndoesMix)]
        if not links:
            break
        # One at a time: excluding one coin may already solve other links.
        data = links[0]
        mixed, linked = data.mixed, data.linked
        if mature[mixed] and not mature[linked]:
            # The mixed coin needs no more rounds; the other one does.
            drop = mixed
            text = message("excl_r2_mature", lang, coin=mixed, other=linked)
        else:
            drop = linked
            key = "excl_r2_toxic" if data.toxic_change else "excl_r2"
            text = message(key, lang, coin=linked, mixed=mixed)
        out[drop] = Exclusion(drop, "R2", True, text)
        keep = [c for c in keep if c != drop]

    fee = wallet.settings.remix_fee_per_round
    for coin in keep:
        if mature[coin] and not profile.remix_mature:
            key = "excl_mature" if fee is None else "excl_mature_fee"
            out[coin] = Exclusion(
                coin,
                SOFT,
                False,
                message(
                    key,
                    lang,
                    coin=coin,
                    profile=profile_label(profile.base, lang),
                    fee=fee,
                ),
            )
    unripe = [c for c in keep if not mature[c]]
    if len(unripe) == 1 and _waits(wallet, profile, unripe[0], height):
        coin = unripe[0]
        wait = profile.solo_wait_blocks
        key = "excl_wait_forever" if wait is None else "excl_wait"
        blocks = None if wait is None else blocks_text(wait, lang)
        out[coin] = Exclusion(
            coin, WAIT, False, message(key, lang, coin=coin, blocks=blocks)
        )
    order = {c: i for i, c in enumerate(pool)}
    excluded = tuple(sorted(out.values(), key=lambda e: order[e.coin]))
    return ExclusionAdvice(
        group=target,
        chosen=chosen,
        keep=tuple(keep),
        keep_soft=tuple(c for c in keep if c not in out),
        excluded=excluded,
    )


def _waits(wallet: Wallet, profile: Profile, coin: str, height: int | None) -> bool:
    """A lone coin still waits for company: always without a limit; with
    one, only while it is younger than the limit, counted from its
    confirmation (without heights there is nothing to count, so no wait)."""
    wait = profile.solo_wait_blocks
    if wait is None:
        return True
    if wait <= 0:
        return False
    at = wallet.tip_height if height is None else height
    confirmed = wallet.outputs()[coin][0].height
    if at is None or confirmed is None:
        return False
    return at - confirmed < wait


def _pick_group(
    wallet: Wallet,
    groups: dict[str, Group],
    mature: dict[str, bool],
    group: Group | None,
) -> tuple[Group | None, bool]:
    if group is not None:
        return group, True
    present = sorted(set(groups.values()), key=SENSITIVITY.index)
    if not present:
        return None, False
    outputs = wallet.outputs()

    def amount(coins: Sequence[str]) -> int:
        return sum(outputs[c][1].amount for c in coins)

    def key(g: Group) -> tuple[bool, int, int, int]:
        members = [c for c, cg in groups.items() if cg is g]
        unripe = [c for c in members if not mature[c]]
        return (not unripe, SENSITIVITY.index(g), -amount(unripe), -amount(members))

    return min(present, key=key), False


def outpoint(wallet: Wallet, coin: str) -> tuple[str, int]:
    """Transaction id and output index of a coin, as Wasabi names it."""
    tx, out = wallet.outputs()[coin]
    vout = out.vout if out.vout is not None else tx.outputs.index(out)
    return tx.id, vout
