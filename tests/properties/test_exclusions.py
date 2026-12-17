"""Properties of the exclusion advice."""

from __future__ import annotations

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from properties.strategies import wallets
from thegreycow.core.model.domain import Group
from thegreycow.core.model.genome import genome
from thegreycow.core.privacy.evaluate import evaluate_coinjoin
from thegreycow.core.privacy.exclusions import exclusions
from thegreycow.core.privacy.params import STANDARD, STRICT
from thegreycow.wallet_file import WalletFile

SETTINGS = settings(
    max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)


@SETTINGS
@given(
    wallets(max_steps=7),
    st.sampled_from([STANDARD, STRICT]),
    st.sampled_from([None, *Group]),
)
def test_the_advice_holds(wf: WalletFile, profile: object, group: object) -> None:
    w = wf.wallet
    advice = exclusions(w, profile, group=group)  # type: ignore[arg-type]
    excluded = [e.coin for e in advice.excluded]
    assert len(excluded) == len(set(excluded))
    hard = {e.coin for e in advice.hard}
    assert set(advice.keep) == set(w.unspent()) - hard
    assert set(advice.keep_soft) == set(advice.keep) - {e.coin for e in advice.soft}
    for e in advice.excluded:
        assert e.reason
        assert e.rule in {"R0", "R1", "R2", "mature"}
    if group is not None:
        assert advice.group is group and advice.chosen
    for coin in advice.keep:
        gen = genome(w, coin, profile)  # type: ignore[arg-type]
        assert gen.group is advice.group
    for e in advice.soft:
        assert genome(w, e.coin, profile).rounds_left == 0  # type: ignore[arg-type]
    for chosen in (advice.keep, advice.keep_soft):
        if chosen:
            report = evaluate_coinjoin(w, chosen, profile)  # type: ignore[arg-type]
            assert not report.rules & {"R0", "R1", "R2"}
