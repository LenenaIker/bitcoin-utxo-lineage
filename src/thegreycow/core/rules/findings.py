"""What a rule found, with a type per kind of finding.

Each finding carries one of the data classes below; its rule follows from
the class, so the two cannot disagree. The explanations (``explain``) match
on the class, and mypy checks that every kind has its sentence.

``as_json`` gives the same object the CLI has always printed in its JSON
``findings[].data``: the fields, without those that are ``None``, plus the
fixed markers of a variant (``"table": true`` and the like).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from enum import StrEnum
from typing import ClassVar

from thegreycow.core.privacy.verdict import Verdict


class RuleId(StrEnum):
    """The rules: R0 to R9, and the checks of a coin sent to a trail cut."""

    R0 = "R0"
    R1 = "R1"
    R2 = "R2"
    R3 = "R3"
    R4 = "R4"
    R5 = "R5"
    R6 = "R6"
    R7 = "R7"
    R8 = "R8"
    R9 = "R9"
    CUT_TAKEN = "CUT_TAKEN"
    CUT_WAIT = "CUT_WAIT"
    CUT_SMALL = "CUT_SMALL"
    CUT_RELATED = "CUT_RELATED"


Pair = tuple[str, str]


@dataclass(frozen=True)
class _Data:
    RULE: ClassVar[RuleId]
    MARKERS: ClassVar[Mapping[str, object]] = {}
    """Fixed keys of this variant in the JSON."""
    JSON_NAMES: ClassVar[Mapping[str, str]] = {}
    """Field -> JSON key, where they differ."""

    def as_json(self) -> dict[str, object]:
        out: dict[str, object] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if value is not None or f.default is not None:
                out[self.JSON_NAMES.get(f.name, f.name)] = value
        return out | dict(self.MARKERS)


# R0


@dataclass(frozen=True)
class Unlabelled(_Data):
    """An unlabelled deposit, or an undeclared payee, in the coin's lineage."""

    RULE = RuleId.R0
    coin: str
    roots: tuple[str, ...]


# R1


@dataclass(frozen=True)
class CrossGroups(_Data):
    """Coins of different traceability groups: a block."""

    RULE = RuleId.R1
    groups: Mapping[int, tuple[str, ...]]


@dataclass(frozen=True)
class CrossGroupsByTable(_Data):
    """Financial trail with untraced, which the mixing table allows at a cost."""

    RULE = RuleId.R1
    MARKERS: ClassVar[Mapping[str, object]] = {"table": True}
    groups: Mapping[int, tuple[str, ...]]


@dataclass(frozen=True)
class CrossGroupsPermissive(_Data):
    """A cross-group merge that permissive R1 lets through, diluted enough."""

    RULE = RuleId.R1
    groups: Mapping[int, tuple[str, ...]]
    anonset: float


@dataclass(frozen=True)
class SameGroup(_Data):
    """Founders of one group that the mixing table keeps apart."""

    RULE = RuleId.R1
    MARKERS: ClassVar[Mapping[str, object]] = {"same_group": True}
    group: int
    pairs: tuple[Pair, ...]


# R2 to R9


@dataclass(frozen=True)
class UndoesMix(_Data):
    RULE = RuleId.R2
    mixed: str
    linked: str
    round: str
    input: str
    k: int
    toxic_change: bool


@dataclass(frozen=True)
class Immature(_Data):
    RULE = RuleId.R3
    coin: str
    anonset: float
    a_min: float
    hops: int
    min_hops: int
    rounds_left: int | None


@dataclass(frozen=True)
class Sisters(_Data):
    RULE = RuleId.R4
    round: str
    coins: tuple[str, ...]
    via: tuple[tuple[str, str], ...] = ()
    """Weak cut returns among ``coins``, each with the output of the round
    it stands for."""


@dataclass(frozen=True)
class FirstLink(_Data):
    """Founders of one group linked for the first time, at a cost."""

    RULE = RuleId.R5
    pairs: tuple[Pair, ...]


@dataclass(frozen=True)
class FreeLink(_Data):
    """Links the mixing table makes free: only information."""

    RULE = RuleId.R5
    MARKERS: ClassVar[Mapping[str, object]] = {"free": True}
    pairs: tuple[Pair, ...]
    cross: bool
    tied: tuple[tuple[str, int], ...] | None = None
    """With ``cross``: the coins that carry the untraced origins."""


@dataclass(frozen=True)
class ReusedAddress(_Data):
    RULE = RuleId.R6
    address: str


@dataclass(frozen=True)
class PostMixChange(_Data):
    RULE = RuleId.R7
    coin: str
    merged: bool
    change: str | None = None
    """The payment change a weak cut return stands for, if not ``coin``."""


@dataclass(frozen=True)
class Intersection(_Data):
    RULE = RuleId.R8
    pair: Pair
    rounds: tuple[str, ...]
    common: tuple[str, ...]
    founders: tuple[str, ...]


@dataclass(frozen=True)
class Cooldown(_Data):
    RULE = RuleId.R9
    coin: str
    elapsed: int
    cooldown: int


# Trail cuts


@dataclass(frozen=True)
class CutTaken(_Data):
    RULE = RuleId.CUT_TAKEN
    coin: str
    cut: str


@dataclass(frozen=True)
class CutWait(_Data):
    RULE = RuleId.CUT_WAIT
    coin: str


@dataclass(frozen=True)
class CutSmall(_Data):
    RULE = RuleId.CUT_SMALL
    JSON_NAMES: ClassVar[Mapping[str, str]] = {"minimum": "min"}
    coin: str
    amount: int
    minimum: int


@dataclass(frozen=True)
class CutRelated(_Data):
    RULE = RuleId.CUT_RELATED
    pairs: tuple[Pair, ...]


FindingData = (
    Unlabelled
    | CrossGroups
    | CrossGroupsByTable
    | CrossGroupsPermissive
    | SameGroup
    | UndoesMix
    | Immature
    | Sisters
    | FirstLink
    | FreeLink
    | ReusedAddress
    | PostMixChange
    | Intersection
    | Cooldown
    | CutTaken
    | CutWait
    | CutSmall
    | CutRelated
)


@dataclass(frozen=True)
class Finding:
    """What one rule found in a spend: its minimum verdict and the facts to
    explain it."""

    verdict: Verdict
    """Minimum verdict of the finding."""
    data: FindingData
    """Facts for the explanation; its class gives the rule."""
    by_bits: bool = False
    """Severity also follows the privacy cost (bits)."""
    bits: float = 0.0
    """Fixed warning bits this finding adds to the cost (R9)."""

    @property
    def rule(self) -> RuleId:
        return self.data.RULE
