"""Scenario parameters, each with where its value comes from.

``[measured]`` values come from a measurement (the source is in the comment);
``[assumed]`` values are assumptions, and the ones that matter are swept.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from typing import Any

TARGETS = (5, 10, 20)
"""Targets compared."""


@dataclass(frozen=True)
class Scenario:
    target: int = 10
    """Same target for both policies. 5: Wasabi Economical against Ahorro;
    10: Wasabi Default against Ahorro with A_min 10; 20: Estandar."""

    weeks: int = 52
    feerate: float = 2.0
    """sat/vB. [measured] 2-3 sat/vB during PoPETs' kruw.io experiment (as38);
    10 is swept as a busier mempool."""

    # Deposits [assumed]
    deposits_per_week: tuple[int, ...] = (0, 1, 2)
    """Drawn uniformly: 0 to 2 a week."""
    deposit_median: int = 1_000_000
    """Log-normal amounts around 0.01 BTC."""
    deposit_sigma: float = 1.0
    deposit_min: int = 50_000
    deposit_max: int = 50_000_000
    class_weights: tuple[tuple[str, float], ...] = (
        ("KYC", 0.5),
        ("P2P-trace", 0.3),
        ("F2F-anon", 0.2),
    )

    # Payments [assumed]
    payment_probability: float = 0.5
    """0 to 1 payment a week."""
    payment_min: int = 100_000
    payment_max: int = 5_000_000
    """Log-uniform between 0.001 and 0.05 BTC."""
    kyc_share: float = 0.15
    """Share of payments to an exchange with KYC. [measured, lower bound] AFT
    2022: at least 6 % of mixed value went straight to exchanges (Wasabi 1.x
    and Samourai, 2018-2022); swept at 6, 15 and 30 %."""
    shop_share: float = 0.6
    """Of the rest, merchants; the remainder goes P2P."""
    declare_payees: bool = True
    """The user says whom each payment went to, as the window at sync time
    would ask. [assumed] exchange
    with KYC -> KYC, shop -> ID (it knows a name or an address), P2P ->
    P2P-trace. ``t10-undeclared`` measures what not answering costs."""
    payee_class: str | None = None
    """When set, every payment is declared with this class (the user always
    pays within the same group). With a single deposit class it gives a
    one-group wallet: TheGreyCow has no groups to keep apart, which leaves
    only what its classification saves."""
    taproot_destinations: float = 0.10
    """Share of payments to a Taproot address. [measured] new outputs, 30-day
    averages of July 2025 (bitcoindev list): P2TR is 8.3 % by value and
    20.0 % by count. The footprint study also tries 0.20 and 0.40: more
    Taproot destinations hide Wasabi's Taproot change better, the case
    least favourable to TheGreyCow."""
    round_payment_share: float = 0.0
    """Share of payments whose amount is a multiple of 100 000 sats, which
    the analyst of the presentation's measures uses to tell the change.
    [assumed] 0.10 there, swept at 0 and 0.30; 0 here keeps the years as
    they were."""
    wasabi_taproot_change: float = 0.875
    """Share of Wasabi 2.8.5 change in Taproot when the wallet has both
    accounts. [measured] regtest/fingerprint.py: 35 of 40 payments
    (``ChangeScriptPubKeyType`` unspecified takes the first clean internal
    key). TheGreyCow's change takes the payment's type."""

    # Coordinator (kruw.io)
    rounds_per_day: int = 24
    """[measured] PoPETs: at least one round an hour, one after another."""
    min_output: int = 9_999
    """[measured] PoPETs, appendix G: kruw.io minimum registrable output."""
    max_inputs: int = 10
    """[measured] Wasabi 2.8.5 MaxInputsRegistrableByWallet."""
    max_outputs: int = 8
    """[assumed] Cap of the greedy decomposition (Wasabi allows 10;
    PoPETs measured 4.95 outputs on average)."""
    input_target_p: float = 0.3
    """Coins a wallet tries to register: 1 + Binomial(9, p), mean 3.7.
    [measured] PoPETs: 3.68 inputs on average with kruw.io."""
    k_min: int = 5
    k_extra: int = 9
    k_p: float = 1 / 3
    """k per denomination: k_min + Binomial(k_extra, k_p), 5 to 14, mean 8.
    [measured] PoPETs: anonscore gain of 7.9 per round with kruw.io."""
    foreign_inputs: tuple[int, int] = (150, 300)
    """[measured] PoPETs: median of 230 inputs per kruw.io round."""

    # Errors and spending behaviour
    consolidate_probability: float = 0.05
    """Chance that a mixed output is merged with 1 to 3 other mixed outputs
    without a payment. [measured, upper bound] calibrated so that the share of
    mixed outputs consolidated (payments included, remixes in the
    denominator) is near ESORICS 2025, fig. 2: about 10 % within a day and
    under 20 % overall. ``tgcsim calibrate`` with Wasabi alone, target 10,
    100 seeds (2026-11-13): A_1 = 0.072, A_365 = 0.199, final outputs
    unspent 0.096 (PoPETs: 0.111), remix share 0.74 (PoPETs: 0.875). The
    lower remix share leaves A_1 short of 0.10 if A_365 is to stay under
    0.20, so the sweep also tries 0.02 and 0.08."""
    consolidate_delay: tuple[tuple[int, int, float], ...] = (
        (0, 0, 0.85),
        (1, 6, 0.10),
        (7, 30, 0.05),
    )
    """(first day, last day, weight) after the round. [measured] ESORICS: most
    of the loss happens within the first day, almost none after a year."""
    toxic_probability: float = 0.05
    """Chance that a payment also takes an unmixed coin. [assumed] swept at
    0, 0.05 and 0.15: nobody has measured it."""
    collector_probability: float = 0.0
    """Weekly chance of sending every mixed coin to another own wallet in
    one transaction. [assumed] swept at 0 and 0.1 (AFT 2022 describes the
    pattern but gives no rate)."""
    group_probability: float = 0.05
    """Chance that a round ignores Wasabi's red-coin isolation (only matters
    with targets 10 and 20). [assumed] swept at 0, 0.05 and 0.15."""

    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def wasabi_isolation(self) -> bool:
        """Wasabi 2.8.5: Default (10) isolates non-private coins, Economical
        (5) does not."""
        return self.target >= 10

    def without_errors(self) -> Scenario:
        return replace(
            self,
            consolidate_probability=0.0,
            toxic_probability=0.0,
            collector_probability=0.0,
            group_probability=0.0,
        )

    def row(self) -> dict[str, Any]:
        """The swept parameters, for the result tables."""
        d = asdict(self)
        keep = (
            "target",
            "feerate",
            "kyc_share",
            "consolidate_probability",
            "toxic_probability",
            "collector_probability",
            "group_probability",
            "declare_payees",
            "payee_class",
            "taproot_destinations",
            "round_payment_share",
        )
        return {k: d[k] for k in keep}


CENTRAL = Scenario()

SWEEP: dict[str, tuple[float, ...]] = {
    "consolidate_probability": (0.02, 0.08),
    "toxic_probability": (0.0, 0.15),
    "group_probability": (0.0, 0.15),
    "collector_probability": (0.1,),
    "kyc_share": (0.06, 0.30),
    "feerate": (10.0,),
}
"""One factor at a time around the central scenario (its own value is the
central one)."""


def sweep_scenarios() -> list[tuple[str, Scenario]]:
    """Every configuration of the sweep, with a short name."""
    out: list[tuple[str, Scenario]] = []
    for target in TARGETS:
        base = replace(CENTRAL, target=target)
        out.append((f"t{target}-central", base))
        out.append((f"t{target}-no-errors", base.without_errors()))
        if target == 10:
            out.append(("t10-undeclared", replace(base, declare_payees=False)))
        one = replace(base, class_weights=(("KYC", 1.0),), payee_class="KYC")
        out.append((f"t{target}-one-group", one))
        out.append((f"t{target}-one-group-no-errors", one.without_errors()))
        for name, values in SWEEP.items():
            if name == "group_probability" and not base.wasabi_isolation:
                continue  # without isolation there is nothing to ignore
            for value in values:
                tag = f"{name.removesuffix('_probability')}={value:g}"
                changes: dict[str, Any] = {name: value}
                out.append((f"t{target}-{tag}", replace(base, **changes)))
    return out
