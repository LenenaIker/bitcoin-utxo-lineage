"""Model parameters. Single source for every number the engine uses."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from thegreycow.core.model.domain import Founder, FounderClass, Group, Settings


class CooldownSeverity(StrEnum):
    """How R9 (spent before the cooldown) is reported."""

    INFO = "info"
    WARNING = "warning"


# Severity derived from the privacy cost, in bits (defaults of every profile).
INFO_BELOW_BITS = 1.0
STRONG_FROM_BITS = 3.0


class MixTreatment(StrEnum):
    """How a kind of pair of founders is treated: free (no link cost), the
    model's cost, or a block."""

    FREE = "free"
    COST = "cost"
    BLOCK = "block"


class SisterTreatment(StrEnum):
    """How merging coinjoin sisters is treated, R4 and R8: a strong warning or
    a
    block. Never milder: remixing them separately does not free them."""

    WARN = "warn"
    BLOCK = "block"


DEFAULT_R1_MAX_P = 1 / 100
"""Default dilution threshold of permissive R1 (see ``Profile.r1_max_p``)."""


@dataclass(frozen=True)
class Profile:
    """A privacy profile: the price of a bit, the maturity thresholds, the mixing table
    and the other parameters of the rules. The built-in ones are in
    ``BUILTIN_PROFILES``."""

    name: str
    p_bit: int
    """Sats you would pay in fees not to halve your possible origins."""
    sybil_discount: float
    """``s`` in the gain formula."""
    a_min: float
    min_blind_hops: int
    cooldown_blocks: int
    cooldown_severity: CooldownSeverity
    cooldown_bits: float
    max_inputs: int
    r1_permissive: bool = False
    r1_max_p: float = DEFAULT_R1_MAX_P
    """Permissive R1 allows a cross-group merge only if every founder of the
    other group ends with p <= this value. Only changed by hand."""
    r3_enabled: bool = True
    """R3 (maturity) can only be disabled by hand."""
    remix_mature: bool = False
    """Mature coins may fill a round (no soft exclusion), as Wasabi does: in
    Maximum privacy anonymity comes first. Elsewhere a small coin waits for
    another candidate instead of paying to remix private coins."""
    solo_wait_blocks: int | None = 1_008
    """Blocks an immature coin with no other candidate of its group waits
    before entering a round alone, so that coins share rounds. 0: it does not
    wait; None:
    it waits until another one comes."""
    remix_cost_warning_pct: float = 2.0
    info_below_bits: float = INFO_BELOW_BITS
    """A privacy cost below this is only information."""
    strong_from_bits: float = STRONG_FROM_BITS
    """From this privacy cost on, a strong warning."""
    mix_identified: MixTreatment = MixTreatment.COST
    """Two founders of the identified group (KYC, ID, UNK)."""
    mix_trail: MixTreatment = MixTreatment.COST
    """Two founders of the financial trail group (P2P-trace)."""
    mix_untraced: MixTreatment = MixTreatment.COST
    """Two founders of the untraced group (F2F, mining)."""
    mix_trail_untraced: MixTreatment = MixTreatment.BLOCK
    """A financial trail founder with an untraced one. The identified group
    with another one is not a setting: it is always R1."""
    sisters: SisterTreatment = SisterTreatment.WARN
    """R4 and R8: a strong warning, or a block. The bits are the same."""
    base: str = ""
    """Built-in profile this one starts from. A built-in profile starts from
    itself; empty means the same as ``name``."""

    def __post_init__(self) -> None:
        if not self.base:
            object.__setattr__(self, "base", self.name)


STANDARD = Profile(
    name="standard",
    p_bit=2_000,
    sybil_discount=0.3,
    a_min=20,
    min_blind_hops=1,
    cooldown_blocks=144,
    cooldown_severity=CooldownSeverity.INFO,
    cooldown_bits=0.0,
    max_inputs=20,
    mix_identified=MixTreatment.FREE,
    mix_trail=MixTreatment.FREE,
    mix_untraced=MixTreatment.FREE,
)

STRICT = Profile(
    name="strict",
    p_bit=20_000,
    sybil_discount=0.5,
    a_min=50,
    min_blind_hops=2,
    cooldown_blocks=144,
    cooldown_severity=CooldownSeverity.WARNING,
    cooldown_bits=1.0,
    max_inputs=3,
    sisters=SisterTreatment.BLOCK,
    remix_mature=True,
    solo_wait_blocks=6,
)

ECONOMY = Profile(
    name="economy",
    p_bit=500,
    sybil_discount=0.3,
    a_min=5,
    min_blind_hops=1,
    cooldown_blocks=144,
    cooldown_severity=CooldownSeverity.INFO,
    cooldown_bits=0.0,
    max_inputs=20,
    mix_identified=MixTreatment.FREE,
    mix_trail=MixTreatment.FREE,
    mix_untraced=MixTreatment.FREE,
    mix_trail_untraced=MixTreatment.FREE,
    solo_wait_blocks=None,
)

BUILTIN_PROFILES: Mapping[str, Profile] = {
    p.name: p for p in (STRICT, STANDARD, ECONOMY)
}
"""From most to least private: the order of the buttons."""

DEFAULT_PROFILE = STANDARD.name

PREFERENCES: tuple[str, ...] = tuple(
    f for f in Profile.__dataclass_fields__ if f not in ("name", "base")
)
"""The fields a user can change."""

# Ranges allowed when changing a profile.
CUSTOM_RANGES: Mapping[str, tuple[float, float]] = {
    "p_bit": (0, 1_000_000),
    "sybil_discount": (0, 0.9),
    "a_min": (5, 500),
    "min_blind_hops": (1, 5),
    "cooldown_blocks": (0, 4_320),
    "max_inputs": (1, 20),
    "remix_cost_warning_pct": (0, 100),
    "r1_max_p": (1 / 10_000, 1 / 10),
    "info_below_bits": (0, 10),
    "strong_from_bits": (0, 10),
    "solo_wait_blocks": (0, 52_560),
}
OPTIONAL_FIELDS: tuple[str, ...] = ("solo_wait_blocks",)
"""Profile fields where None is a value (no limit)."""


MIX_FIELDS: tuple[str, ...] = (
    "mix_identified",
    "mix_trail",
    "mix_untraced",
    "mix_trail_untraced",
)
"""The mixing table, in the order the settings window shows it."""

_MIX_FIELD_OF: Mapping[frozenset[Group], str] = {
    frozenset({Group.IDENTIFIED}): "mix_identified",
    frozenset({Group.FINANCIAL_TRAIL}): "mix_trail",
    frozenset({Group.UNTRACED}): "mix_untraced",
    frozenset({Group.FINANCIAL_TRAIL, Group.UNTRACED}): "mix_trail_untraced",
}


def mix_field(a: Group, b: Group) -> str | None:
    """The table field of a pair of groups, or None for the identified group
    with another one (always R1, not a setting)."""
    return _MIX_FIELD_OF.get(frozenset({a, b}))


def mix_treatment(profile: Profile, a: Group, b: Group) -> MixTreatment | None:
    """How ``profile`` treats a pair of founders of groups ``a`` and ``b``."""
    field = mix_field(a, b)
    return None if field is None else getattr(profile, field)


def opens_cross_group(profile: Profile) -> bool:
    """The table lets a financial trail founder join an untraced one without
    a block: the confirmation repeats the warning of R1."""
    return profile.mix_trail_untraced is not MixTreatment.BLOCK


def sisters_block(profile: Profile) -> bool:
    """R4 and R8 block in ``profile``."""
    return profile.sisters is SisterTreatment.BLOCK


def custom_profile(name: str, base: Profile, overrides: Mapping[str, Any]) -> Profile:
    """Build a profile from ``base`` plus changes, checking the allowed ranges.

    The result remembers the built-in profile it starts from."""
    for key, value in overrides.items():
        if key not in PREFERENCES:
            raise ValueError(f"unknown profile parameter: {key}")
        if key in CUSTOM_RANGES and not (key in OPTIONAL_FIELDS and value is None):
            low, high = CUSTOM_RANGES[key]
            if not low <= value <= high:
                raise ValueError(f"{key}={value} outside [{low}, {high}]")
    for key in (*MIX_FIELDS, "sisters"):
        if key in overrides:
            kind = type(getattr(base, key))
            overrides = {**overrides, key: kind(overrides[key])}
    result = replace(base, name=name, base=base.base, **overrides)
    if result.info_below_bits > result.strong_from_bits:
        raise ValueError("info_below_bits must not exceed strong_from_bits")
    return result


def profile_changes(profile: Profile) -> dict[str, Any]:
    """The fields in which ``profile`` differs from its built-in base."""
    base = BUILTIN_PROFILES[profile.base]
    return {
        f: getattr(profile, f)
        for f in PREFERENCES
        if getattr(profile, f) != getattr(base, f)
    }


def matching_builtin(profile: Profile) -> str | None:
    """The built-in profile with exactly these values, if any: the button
    shown as selected."""
    for name, builtin in BUILTIN_PROFILES.items():
        if all(getattr(profile, f) == getattr(builtin, f) for f in PREFERENCES):
            return name
    return None


def adjust(profile: Profile, changes: Mapping[str, Any]) -> Profile:
    """``profile`` with ``changes`` on top, checked against the ranges.

    If the result has exactly the values of a built-in profile, it starts
    from that one, so its button shows as selected and nothing is stored
    as a change. A profile named after its base (the active profile) keeps
    that name when the base moves."""
    merged = {**profile_changes(profile), **changes}
    result = custom_profile(profile.name, BUILTIN_PROFILES[profile.base], merged)
    match = matching_builtin(result)
    if match is not None and match != result.base:
        name = match if profile.name == profile.base else profile.name
        return replace(BUILTIN_PROFILES[match], name=name)
    return result


def reset(profile: Profile) -> Profile:
    """Back to the built-in profile ``profile`` starts from."""
    return replace(BUILTIN_PROFILES[profile.base], name=profile.name)


DEFAULT_GROUPS: Mapping[FounderClass, Group] = {
    FounderClass.KYC: Group.IDENTIFIED,
    FounderClass.ID: Group.IDENTIFIED,
    FounderClass.UNK: Group.IDENTIFIED,
    FounderClass.P2P_TRACE: Group.FINANCIAL_TRAIL,
    FounderClass.F2F_KNOWN: Group.UNTRACED,
    FounderClass.F2F_ANON: Group.UNTRACED,
    FounderClass.MIN: Group.UNTRACED,
    FounderClass.REV: Group.IDENTIFIED,
}


def group_of(cls: FounderClass, overrides: Mapping[FounderClass, Group]) -> Group:
    """Traceability group of a class, after the user's settings. A
    revelation is always identified: it cannot be moved ("Monedas
    reveladas, detalles", point 3)."""
    if cls is FounderClass.REV:
        return Group.IDENTIFIED
    return overrides.get(cls, DEFAULT_GROUPS[cls])


# sens(f): how much it hurts to lose privacy on a founder of this class.
SENSITIVITY: Mapping[FounderClass, float] = {
    FounderClass.KYC: 1.0,
    FounderClass.ID: 0.8,
    FounderClass.UNK: 0.8,
    FounderClass.P2P_TRACE: 0.6,
    FounderClass.F2F_KNOWN: 0.4,
    FounderClass.F2F_ANON: 0.3,
    FounderClass.MIN: 0.2,
    FounderClass.REV: 1.0,
}

# sens(f, g) for linking two founders for the first time.
PAIR_SAME_PROVIDER = 0.1  # two deposits of the same KYC or ID provider
PAIR_KYC_ID = 0.3  # other KYC or ID pairs
PAIR_UNK_OR_SAME_CLASS = 0.5  # UNK involved, or both founders of the same class
PAIR_SAME_GROUP = 0.7  # different classes of the same group
PAIR_CROSS_GROUP = 1.0  # different groups, only with R1 permissive

LINK_BITS = 10.0
"""``E``: a full link costs as much as shrinking an anonset of ~1000 to 1."""

MAX_PENALTY_LEVELS = 3
"""Remix penalties look back at most this many levels (design v2)."""


_IDENTIFYING = frozenset({FounderClass.KYC, FounderClass.ID})


def pair_sensitivity(
    f: Founder, g: Founder, settings: Settings, profile: Profile | None = None
) -> float:
    """sens(f, g), from the most to the least specific case.

    With a profile, a pair its mixing table marks free costs nothing; the
    other treatments keep the model's value (a blocked pair never gets to
    be spent)."""
    overrides = settings.group_overrides
    gf, gg = group_of(f.cls, overrides), group_of(g.cls, overrides)
    # A revelation is another observer: the mixing table, which says what the
    # user does not mind joining, never frees it ("Monedas reveladas,
    # detalles", point 3).
    if FounderClass.REV in (f.cls, g.cls):
        if f.cls == g.cls:
            return PAIR_UNK_OR_SAME_CLASS
        return PAIR_CROSS_GROUP
    if profile is not None and mix_treatment(profile, gf, gg) is MixTreatment.FREE:
        return 0.0
    if gf != gg:
        return PAIR_CROSS_GROUP
    both_identifying = f.cls in _IDENTIFYING and g.cls in _IDENTIFYING
    if both_identifying and f.provider is not None and f.provider == g.provider:
        return PAIR_SAME_PROVIDER
    if FounderClass.UNK in (f.cls, g.cls):
        return PAIR_UNK_OR_SAME_CLASS
    if both_identifying:
        return PAIR_KYC_ID
    if f.cls == g.cls:
        return PAIR_UNK_OR_SAME_CLASS
    return PAIR_SAME_GROUP
