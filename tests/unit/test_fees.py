"""Transaction sizes, fees and the change decision (Bitcoin Core waste)."""

from __future__ import annotations

import pytest

from thegreycow.core.select.fees import (
    FeeError,
    ScriptType,
    change_type,
    descriptor_type,
    plan,
    script_type,
    tx_weight,
    vsize,
)

W, T = ScriptType.P2WPKH, ScriptType.P2TR


@pytest.mark.parametrize(
    ("inputs", "outputs", "expected"),
    [
        ([W], [W], 110),  # 109.5 vB, the classic 1-in 1-out P2WPKH
        ([W], [W, W], 141),
        ([W, W], [W, W], 209),
        ([T], [T], 111),
        ([T], [T, T], 154),
        ([ScriptType.P2PKH], [ScriptType.P2PKH, ScriptType.P2PKH], 226),
    ],
)
def test_known_sizes(
    inputs: list[ScriptType], outputs: list[ScriptType], expected: int
) -> None:
    assert vsize(tx_weight(inputs, outputs)) == expected


@pytest.mark.parametrize(
    ("address", "kind"),
    [
        ("bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq", ScriptType.P2WPKH),
        ("bcrt1q6z64a43mjgkcq0ul2znwneq3spghrlau9slefp", ScriptType.P2WPKH),
        (
            "bc1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qccfmv3",
            ScriptType.P2WSH,
        ),
        (
            "bcrt1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqc8gma6",
            ScriptType.P2TR,
        ),
        ("1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2", ScriptType.P2PKH),
        ("mipcBbFg9gMiCh81Kj8tqqdgoZub1ZJRfn", ScriptType.P2PKH),
        ("3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy", ScriptType.P2SH_P2WPKH),
        (None, ScriptType.P2WPKH),
    ],
)
def test_script_type_from_address(address: str | None, kind: ScriptType) -> None:
    assert script_type(address) == kind


def test_change_when_the_excess_pays_for_it() -> None:
    p = plan([1_000_000], [W], 400_000, feerate=5)
    assert p.has_change
    assert p.fee == 5 * 141
    assert p.change == 1_000_000 - 400_000 - 705
    assert p.change_cost == 680  # 68 vB at 10 sat/vB
    assert p.total == 705 + 680
    assert p.excess == 0


def test_no_change_when_it_costs_more_than_the_excess() -> None:
    # Excess over payment and fee without change: 1000 sats. A change costs
    # 31 vB * 5 = 155 now plus 680 later, so the excess pays for it...
    assert plan([100_000], [W], 100_000 - 550 - 1000, feerate=5).has_change
    # ...but 800 sats of excess do not cover 835.
    p = plan([100_000], [W], 100_000 - 550 - 800, feerate=5)
    assert not p.has_change
    assert p.excess == 800
    assert p.fee == 550 + 800
    assert p.change_cost == 0


def test_no_dust_change() -> None:
    # Free to spend later: only the dust limit (294 sats) decides.
    assert plan([10_000], [W], 9_000, feerate=1, long_term_feerate=0).change == 859
    p = plan([10_000], [W], 9_600, feerate=1, long_term_feerate=0)
    assert not p.has_change  # 259 sats of change would be dust
    assert p.excess == 290


def test_low_long_term_feerate_makes_change_cheap() -> None:
    expensive = plan([1_000_000], [W], 400_000, feerate=5, long_term_feerate=50)
    cheap = plan([1_000_000], [W], 400_000, feerate=5, long_term_feerate=1)
    assert expensive.change_cost == 3_400
    assert cheap.change_cost == 68


def test_taproot_change() -> None:
    p = plan([1_000_000], [T], 400_000, feerate=2, payment=W, change=T)
    assert p.weight == tx_weight([T], [W, T])
    assert p.change_cost == 580  # 57.5 vB rounds up to 58


def test_insufficient_inputs() -> None:
    with pytest.raises(FeeError, match="do not cover"):
        plan([1_000], [W], 1_000, feerate=1)
    with pytest.raises(FeeError):
        plan([], [], 1, feerate=1)


@pytest.mark.parametrize(
    ("payment", "available", "inputs", "expected"),
    [
        (T, (W, T), (W,), T),  # the payment's type when the wallet has it
        (W, (W, T), (T, T), W),
        (T, (W,), (W,), W),  # wallet without Taproot: the inputs decide
        (ScriptType.P2PKH, (W, T), (T, T, W), T),
        (ScriptType.P2PKH, (W, T), (T, W), W),  # tie: earlier descriptor
        (ScriptType.P2PKH, (W, T), (ScriptType.P2WSH,), W),  # no match: first
    ],
)
def test_change_type(
    payment: ScriptType,
    available: tuple[ScriptType, ...],
    inputs: tuple[ScriptType, ...],
    expected: ScriptType,
) -> None:
    assert change_type(payment, available, inputs) == expected


def test_change_type_needs_a_descriptor() -> None:
    with pytest.raises(FeeError):
        change_type(W, (), (W,))


@pytest.mark.parametrize(
    ("descriptor", "expected"),
    [
        ("tr([d34db33f/86h/1h/0h]tpubX/<0;1>/*)", T),
        ("wpkh([d34db33f/84h/1h/0h]tpubX/<0;1>/*)#abcd", W),
        ("sh(wpkh(tpubX/<0;1>/*))", ScriptType.P2SH_P2WPKH),
        ("pkh(tpubX/<0;1>/*)", ScriptType.P2PKH),
    ],
)
def test_descriptor_type(descriptor: str, expected: ScriptType) -> None:
    assert descriptor_type(descriptor) == expected


def test_plan_records_the_change_type() -> None:
    assert plan([1_000_000], [W], 400_000, feerate=5, change=T).change_type == T
