"""Verdicts and how severity follows from the privacy cost."""

from __future__ import annotations

from enum import IntEnum

from thegreycow.core.privacy.params import INFO_BELOW_BITS, STRONG_FROM_BITS

ZERO_BITS = 1e-9


class Verdict(IntEnum):
    """Ordered from mildest to most severe, so ``max`` gives the overall one."""

    PERMIT = 0
    INFO = 1
    WARNING = 2
    STRONG_WARNING = 3
    RECOMMENDATION = 4
    """Only for coinjoin candidates: do not register these coins together."""
    BLOCK = 5


def severity_from_bits(
    bits: float,
    info_below: float = INFO_BELOW_BITS,
    strong_from: float = STRONG_FROM_BITS,
) -> Verdict:
    """Less than ``info_below`` bits (1 by default): info; up to
    ``strong_from`` (3): warning; from there on: strong warning."""
    if bits <= ZERO_BITS:
        return Verdict.PERMIT
    if bits < info_below:
        return Verdict.INFO
    if bits < strong_from:
        return Verdict.WARNING
    return Verdict.STRONG_WARNING
