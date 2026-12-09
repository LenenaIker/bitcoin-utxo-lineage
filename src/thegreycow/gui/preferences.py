"""What the settings window edits, without Qt.

A ``Draft`` holds every setting of one wallet while the window is open:
the active profile, the model settings (groups and fees), the app settings
and, for a data directory, the sync gap. Each change returns a new draft
or raises ``ValueError``, so the window only shows what these functions
say: which button is selected, which fields are changed and what "back to
the profile" does. Nothing is written until the window is accepted.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from thegreycow.cbf import ChainError
from thegreycow.core import (
    BUILTIN_PROFILES,
    CUSTOM_RANGES,
    DEFAULT_GROUPS,
    DEFAULT_LONG_TERM_FEERATE,
    GROUP_NAMES,
    LINK_BITS,
    MAX_PENALTY_LEVELS,
    MIX_FIELDS,
    PAIR_CROSS_GROUP,
    PAIR_KYC_ID,
    PAIR_SAME_GROUP,
    PAIR_SAME_PROVIDER,
    PAIR_UNK_OR_SAME_CLASS,
    PREFERENCES,
    SENSITIVITY,
    CooldownSeverity,
    FounderClass,
    Group,
    MixTreatment,
    Profile,
    Settings,
    SisterTreatment,
    adjust,
    fmt_number,
    matching_builtin,
    message,
    opens_cross_group,
    profile_changes,
)
from thegreycow.core import reset as reset_profile
from thegreycow.errors import LocalizedError
from thegreycow.gui.strings import tr
from thegreycow.net import parse_proxy
from thegreycow.wallet_file import PORT_RANGE, AppSettings

SHOWN = ("a_min", "p_bit", "max_inputs")
"""Fields of the Profile tab in view; the rest go under "Advanced"."""
R1_FIELDS = ("r1_permissive", "r1_max_p")
"""Changed only in the R1 tab, never by a button."""
MIX_TAB_FIELDS = (*MIX_FIELDS, "sisters")
"""Fields of the Mixing tab: the table and coinjoin sisters (R4 and R8)."""
ADVANCED = tuple(
    f
    for f in PREFERENCES
    if f not in SHOWN and f not in R1_FIELDS and f not in MIX_TAB_FIELDS
)
"""The Profile tab's folded fields. The Mixing tab has its own."""

STOP_GAP_RANGE = (20, 10_000)
REMIX_FEE_RANGE = (0, 1_000_000)
LONG_TERM_FEERATE_RANGE = (0.1, 10_000.0)


class SettingError(LocalizedError, ValueError):
    """A change the window refuses, with the key of its message (one of
    the window's strings, not of the core)."""

    @staticmethod
    def _plain(key: str, fields: dict[str, Any]) -> str:
        return f"{key}: {fields}"

    def text(self, lang: str) -> str:
        shown = {
            k: value_text(self.fields.get("field", k), v, lang) if k != "field" else v
            for k, v in self.fields.items()
        }
        if "field" in shown:
            shown["field"] = field_name(self.fields["field"], lang)
        return tr(self.key, lang).format(**shown)


@dataclass(frozen=True)
class Draft:
    profile: Profile
    settings: Settings
    app: AppSettings
    stop_gap: int | None = None
    """Addresses without use the sync looks ahead; None: not a data
    directory, so there is no sync to set."""
    proxy: str | None = None
    """``auto``, ``none`` or ``IP:PORT`` (thegreycow.net); None: not a data
    directory."""
    clearnet: bool | None = None
    """A remote Electrum server may be used without Tor; None: the data
    directory does not read Electrum."""

    # What the window shows

    @property
    def selected(self) -> str | None:
        """The built-in profile whose button shows as selected: only when
        nothing is changed."""
        return matching_builtin(self.profile)

    @property
    def changed(self) -> frozenset[str]:
        """Fields that differ from the profile the draft starts from."""
        return frozenset(profile_changes(self.profile))

    def base_value(self, field: str) -> Any:
        """The value of ``field`` in the profile the draft starts from."""
        return getattr(BUILTIN_PROFILES[self.profile.base], field)

    def group_of(self, cls: FounderClass) -> Group:
        return self.settings.group_overrides.get(cls, DEFAULT_GROUPS[cls])

    # Changes

    def pick(self, name: str) -> Draft:
        """Press a button: exactly that built-in profile, mixing table
        included. It also turns permissive R1 off, since no button relaxes
        the identified group's R1."""
        return replace(self, profile=BUILTIN_PROFILES[name])

    def change(self, field: str, value: Any) -> Draft:
        """One profile field; ``ValueError`` if it is out of range."""
        if field not in PREFERENCES:
            raise ValueError(f"unknown profile parameter: {field}")
        if field in CUSTOM_RANGES:
            _check(field, value, CUSTOM_RANGES[field])
        if field in MIX_FIELDS:
            value = MixTreatment(value)
        if field == "sisters":
            value = SisterTreatment(value)
        info = value if field == "info_below_bits" else self.profile.info_below_bits
        strong = value if field == "strong_from_bits" else self.profile.strong_from_bits
        if info > strong:
            raise SettingError("set_err_thresholds", info=info, strong=strong)
        return replace(self, profile=adjust(self.profile, {field: value}))

    def reset(self) -> Draft:
        """ "Back to the profile": drop every change, R1 included."""
        return replace(self, profile=reset_profile(self.profile))

    def set_group(self, cls: FounderClass, group: Group) -> Draft:
        overrides = dict(self.settings.group_overrides)
        if group == DEFAULT_GROUPS[cls]:
            overrides.pop(cls, None)
        else:
            overrides[cls] = group
        return replace(self, settings=replace(self.settings, group_overrides=overrides))

    def set_fees(
        self, *, long_term_feerate: float | None, remix_fee_per_round: int | None
    ) -> Draft:
        """None keeps the built-in default of each one."""
        _check("long_term_feerate", long_term_feerate, LONG_TERM_FEERATE_RANGE)
        _check("remix_fee_per_round", remix_fee_per_round, REMIX_FEE_RANGE)
        settings = replace(
            self.settings,
            long_term_feerate=long_term_feerate,
            remix_fee_per_round=remix_fee_per_round,
        )
        return replace(self, settings=settings)

    def set_app(self, *, wasabi_port: int, coordinator: str | None) -> Draft:
        _check("wasabi_port", wasabi_port, PORT_RANGE)
        app = AppSettings(
            wasabi_port=wasabi_port, coordinator=(coordinator or "").strip() or None
        )
        return replace(self, app=app)

    def set_stop_gap(self, stop_gap: int) -> Draft:
        if self.stop_gap is None:
            raise ValueError("stop_gap only applies to a data directory")
        _check("stop_gap", stop_gap, STOP_GAP_RANGE)
        return replace(self, stop_gap=stop_gap)

    def set_network(self, *, proxy: str, clearnet: bool | None) -> Draft:
        """The proxy and, with Electrum, the permission to go without Tor."""
        if self.proxy is None:
            raise ValueError("the proxy only applies to a data directory")
        try:
            proxy = parse_proxy(proxy)
        except ChainError:
            raise SettingError("set_err_proxy", proxy=proxy.strip()) from None
        if self.clearnet is None:
            clearnet = None
        return replace(self, proxy=proxy, clearnet=clearnet)


def _check(name: str, value: float | None, bounds: tuple[float, float]) -> None:
    if value is None:
        return
    low, high = bounds
    if not low <= value <= high:
        raise SettingError("set_err_range", field=name, low=low, high=high)


def differences(before: Draft, after: Draft) -> dict[str, tuple[Any, Any]]:
    """What accepting ``after`` changes, by setting: (old, new). The base
    profile counts as one setting, so the confirmation can say it."""
    out: dict[str, tuple[Any, Any]] = {}
    if before.profile.base != after.profile.base:
        out["base"] = (before.profile.base, after.profile.base)
    for field in PREFERENCES:
        old, new = getattr(before.profile, field), getattr(after.profile, field)
        if old != new:
            out[field] = (old, new)
    classes = set(before.settings.group_overrides) | set(after.settings.group_overrides)
    for cls in sorted(classes, key=lambda c: c.value):
        old_g, new_g = before.group_of(cls), after.group_of(cls)
        if old_g != new_g:
            out[f"group:{cls.value}"] = (old_g, new_g)
    for name in ("long_term_feerate", "remix_fee_per_round"):
        old, new = getattr(before.settings, name), getattr(after.settings, name)
        if old != new:
            out[name] = (old, new)
    for name in ("wasabi_port", "coordinator"):
        old, new = getattr(before.app, name), getattr(after.app, name)
        if old != new:
            out[name] = (old, new)
    for name in ("stop_gap", "proxy", "clearnet"):
        old, new = getattr(before, name), getattr(after, name)
        if old != new:
            out[name] = (old, new)
    return out


def relaxes_r1(before: Draft, after: Draft) -> bool:
    """Accepting ``after`` turns permissive R1 on or widens its threshold:
    the confirmation repeats the warning."""
    a, b = before.profile, after.profile
    if not b.r1_permissive:
        return False
    return not a.r1_permissive or b.r1_max_p > a.r1_max_p


def opens_mix(before: Draft, after: Draft) -> bool:
    """Accepting ``after`` lets a financial trail coin join an untraced one
    without a block, when ``before`` did not (pressing Economy, or the table
    changed by hand): the confirmation warns that it ties the cash to the
    bank trail for good."""
    return opens_cross_group(after.profile) and not opens_cross_group(before.profile)


MODEL_PAIRS: Mapping[str, float] = {
    "pair_same_provider": PAIR_SAME_PROVIDER,
    "pair_kyc_id": PAIR_KYC_ID,
    "pair_same_class": PAIR_UNK_OR_SAME_CLASS,
    "pair_same_group": PAIR_SAME_GROUP,
    "pair_cross_group": PAIR_CROSS_GROUP,
}
"""The cost of linking two founders, by kind of pair (read only)."""


def model_values() -> dict[str, float]:
    """The model the Model tab shows and nobody changes: the sensitivity of
    each class, the pair costs, ``E`` and the remix penalty levels."""
    values: dict[str, float] = {
        f"sens:{cls.value}": SENSITIVITY[cls] for cls in FounderClass
    }
    values.update(MODEL_PAIRS)
    values["link_bits"] = LINK_BITS
    values["penalty_levels"] = MAX_PENALTY_LEVELS
    return values


# Text for the window and its confirmation

INT_FIELDS = (
    "p_bit",
    "min_blind_hops",
    "cooldown_blocks",
    "max_inputs",
    "solo_wait_blocks",
)
DECIMALS: Mapping[str, int] = {
    "a_min": 0,
    "sybil_discount": 2,
    "cooldown_bits": 1,
    "remix_cost_warning_pct": 1,
    "info_below_bits": 1,
    "strong_from_bits": 1,
}
"""Profile fields with decimals, and how many the window shows."""
EXTRA_RANGES: Mapping[str, tuple[float, float]] = {"cooldown_bits": (0, 10)}
"""Bounds of the spin box for a field without a range in ``CUSTOM_RANGES``."""


def denominator(p: float) -> int:
    """``r1_max_p`` as the N of 1/N the window shows."""
    return round(1 / p)


def value_text(field: str, value: Any, lang: str) -> str:
    """A setting's value as the window shows it."""
    if field == "base":
        return message(f"profile_name_{value}", lang)
    if value is None and field == "long_term_feerate":
        shown = fmt_number(DEFAULT_LONG_TERM_FEERATE, lang)
        return tr("set_default_value", lang).format(value=shown)
    if value is None and field == "solo_wait_blocks":
        return tr("set_wait_forever", lang)
    if value is None:
        return tr("set_not_given", lang)
    if isinstance(value, MixTreatment):
        return tr(f"mix_{value.value}", lang)
    if isinstance(value, SisterTreatment):
        return tr(f"sisters_{value.value}", lang)
    if isinstance(value, str) or field == "wasabi_port":
        return str(value)
    if isinstance(value, bool):
        return tr("yes" if value else "no", lang)
    if isinstance(value, CooldownSeverity):
        return tr(f"severity_{value.value}", lang)
    if isinstance(value, Group):
        return GROUP_NAMES[value][lang]
    if field == "r1_max_p":
        return f"1/{fmt_number(denominator(value), lang)}"
    if isinstance(value, float) and not value.is_integer():
        return fmt_number(value, lang, DECIMALS.get(field, 2))
    return fmt_number(value, lang)


def field_name(key: str, lang: str) -> str:
    """Name of a setting in the confirmation."""
    if key == "base":
        return tr("set_base", lang)
    if key.startswith("group:"):
        return key.removeprefix("group:")
    if key in PREFERENCES:
        return tr(f"pref_{key}", lang)
    return tr(SETTING_KEYS[key], lang)


SETTING_KEYS: Mapping[str, str] = {
    "long_term_feerate": "set_long_term_feerate",
    "remix_fee_per_round": "set_remix_fee",
    "wasabi_port": "set_wasabi_port",
    "coordinator": "set_coordinator",
    "stop_gap": "f_stop_gap",
    "proxy": "f_proxy",
    "clearnet": "f_clearnet",
}


def change_lines(before: Draft, after: Draft, lang: str) -> list[str]:
    """One line per setting that accepting ``after`` changes."""
    lines = []
    for key, (old, new) in differences(before, after).items():
        field = key.removeprefix("group:")
        lines.append(
            tr("set_change_line", lang).format(
                name=field_name(key, lang),
                old=value_text(field, old, lang),
                new=value_text(field, new, lang),
            )
        )
    return lines


def profile_state(d: Draft, lang: str) -> str:
    """ "Profile: Default." or "Profile: Default, with 2 changes."."""
    name = message(f"profile_name_{d.profile.base}", lang)
    n = len(d.changed)
    if not n:
        return tr("set_profile_state", lang).format(name=name)
    if n == 1:
        return tr("set_profile_state_one", lang).format(name=name)
    return tr("set_profile_state_changed", lang).format(name=name, n=n)
