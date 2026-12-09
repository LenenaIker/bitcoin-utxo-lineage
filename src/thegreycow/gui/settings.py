"""The settings window.

It edits a ``Draft`` and shows what ``thegreycow.gui.preferences`` says
about it: which button is selected, which fields are changed and their
built-in value. Accepting hands the draft back to the window that opened
it, which confirms and saves; cancelling changes nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from thegreycow.core import (
    BUILTIN_PROFILES,
    CUSTOM_RANGES,
    DEFAULT_GROUPS,
    DEFAULT_LONG_TERM_FEERATE,
    GROUP_NAMES,
    MIX_FIELDS,
    ORIGIN_CLASSES,
    CooldownSeverity,
    FounderClass,
    Group,
    MixTreatment,
    SisterTreatment,
    fmt_number,
    message,
)
from thegreycow.gui.colours import ORANGE, RED
from thegreycow.gui.common import InfoRow, error_text, ok_cancel
from thegreycow.gui.preferences import (
    ADVANCED,
    DECIMALS,
    EXTRA_RANGES,
    INT_FIELDS,
    LONG_TERM_FEERATE_RANGE,
    REMIX_FEE_RANGE,
    SHOWN,
    STOP_GAP_RANGE,
    Draft,
    denominator,
    model_values,
    profile_state,
    value_text,
)
from thegreycow.gui.strings import tr
from thegreycow.wallet_file import PORT_RANGE

Editor = QSpinBox | QDoubleSpinBox | QCheckBox | QComboBox

CHOICES: dict[str, tuple[type[StrEnum], str]] = {
    **{field: (MixTreatment, "mix_") for field in MIX_FIELDS},
    "sisters": (SisterTreatment, "sisters_"),
    "cooldown_severity": (CooldownSeverity, "severity_"),
}
"""The fields picked from a list: their values and the prefix of the
strings that name them."""


class SettingsDialog(QDialog):
    def __init__(self, draft: Draft, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.lang = lang
        self.start = draft
        self.draft = draft
        self.setWindowTitle(tr("settings_title", lang))
        self.editors: dict[str, Editor] = {}
        self.labels: dict[str, QLabel] = {}
        self.group_boxes: dict[FounderClass, QComboBox] = {}
        self._filling = False

        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {RED}")
        self.tabs = QTabWidget()
        self.tabs.addTab(self._profile_tab(), tr("set_tab_profile", lang))
        self.tabs.addTab(self._mix_tab(), tr("set_tab_mix", lang))
        self.tabs.addTab(self._r1_tab(), tr("set_tab_r1", lang))
        self.tabs.addTab(self._groups_tab(), tr("set_tab_groups", lang))
        self.tabs.addTab(self._fees_tab(), tr("set_tab_fees", lang))
        self.tabs.addTab(self._network_tab(), tr("set_tab_network", lang))
        self.tabs.addTab(self._model_tab(), tr("set_tab_model", lang))
        self.buttons = ok_cancel(self)
        # One reset for the Profile, Mixing and R1 tabs, below them all, so
        # it is seen from each of them.
        self.reset_button = self.buttons.addButton(
            tr("set_reset", lang), QDialogButtonBox.ButtonRole.ResetRole
        )
        self.reset_button.setToolTip(tr("set_reset_tip", lang))
        self.reset_button.clicked.connect(self.reset)

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.error)
        layout.addWidget(self.buttons)
        self._fill()

    # Tabs

    def _profile_tab(self) -> QWidget:
        lang = self.lang
        tab = QWidget()
        layout = QVBoxLayout(tab)
        about = QLabel(tr("set_profile_about", lang))
        about.setWordWrap(True)
        layout.addWidget(about)
        row = QHBoxLayout()
        self.profile_buttons: dict[str, QPushButton] = {}
        for name in BUILTIN_PROFILES:
            button = QPushButton(message(f"profile_name_{name}", lang))
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, n=name: self.pick(n))
            self.profile_buttons[name] = button
            row.addWidget(button)
        layout.addLayout(row)
        self.state = QLabel()
        layout.addWidget(self.state)
        shown = QFormLayout()
        for field in SHOWN:
            self._add_field(shown, field)
        layout.addLayout(shown)
        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText(tr("set_advanced", lang))
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_toggle.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.advanced = QWidget()
        advanced = QFormLayout(self.advanced)
        for field in ADVANCED:
            self._add_field(advanced, field)
        self.advanced.setVisible(False)
        self.advanced_toggle.toggled.connect(self._fold)
        layout.addWidget(self.advanced_toggle)
        layout.addWidget(self.advanced)
        layout.addStretch(1)
        return tab

    def _mix_tab(self) -> QWidget:
        lang = self.lang
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(
            InfoRow(tr("set_mix_short", lang), tr("set_mix_about", lang), lang)
        )
        form = QFormLayout()
        for field in MIX_FIELDS:
            self._add_field(form, field)
        form.addRow(tr("set_mix_fixed", lang), QLabel(tr("set_mix_fixed_value", lang)))
        layout.addLayout(form)
        layout.addWidget(
            InfoRow(tr("set_sisters_short", lang), tr("set_sisters_about", lang), lang)
        )
        sisters = QFormLayout()
        self._add_field(sisters, "sisters")
        layout.addLayout(sisters)
        layout.addStretch(1)
        return tab

    def _r1_tab(self) -> QWidget:
        lang = self.lang
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(
            InfoRow(tr("set_r1_short", lang), tr("set_r1_about", lang), lang)
        )
        form = QFormLayout()
        self._add_field(form, "r1_permissive")
        self._add_field(form, "r1_max_p")
        layout.addLayout(form)
        warning = QLabel(tr("set_r1_warning", lang))
        warning.setWordWrap(True)
        warning.setStyleSheet(f"color: {ORANGE}")
        layout.addWidget(warning)
        layout.addStretch(1)
        return tab

    def _groups_tab(self) -> QWidget:
        lang = self.lang
        tab = QWidget()
        layout = QVBoxLayout(tab)
        about = QLabel(tr("set_groups_about", lang))
        about.setWordWrap(True)
        layout.addWidget(about)
        form = QFormLayout()
        for cls in ORIGIN_CLASSES:  # a revelation is always identified
            box = QComboBox()
            for group in Group:
                box.addItem(GROUP_NAMES[group][lang], int(group))
            box.currentIndexChanged.connect(lambda _=0, c=cls: self._group_changed(c))
            self.group_boxes[cls] = box
            label = QLabel(cls.value)
            self.labels[f"group:{cls.value}"] = label
            form.addRow(label, box)
        layout.addLayout(form)
        layout.addStretch(1)
        return tab

    def _fees_tab(self) -> QWidget:
        lang = self.lang
        tab = QWidget()
        form = QFormLayout(tab)
        self.long_term = QDoubleSpinBox()
        low, high = LONG_TERM_FEERATE_RANGE
        # The minimum, one step below the range, means "built-in".
        self.long_term.setRange(low - 0.1, high)
        self.long_term.setDecimals(1)
        self.long_term.setSpecialValueText(
            tr("set_default_value", lang).format(
                value=value_text("long_term_feerate", DEFAULT_LONG_TERM_FEERATE, lang)
            )
        )
        self.remix_fee = QSpinBox()
        low_fee, high_fee = REMIX_FEE_RANGE
        self.remix_fee.setRange(int(low_fee) - 1, int(high_fee))
        self.remix_fee.setSpecialValueText(tr("set_not_given", lang))
        for box in (self.long_term, self.remix_fee):
            box.valueChanged.connect(self._fees_changed)
        form.addRow(tr("set_long_term_feerate", lang), self.long_term)
        form.addRow(tr("set_remix_fee", lang), self.remix_fee)
        return tab

    def _network_tab(self) -> QWidget:
        """The sync, Tor and Wasabi: how the app reaches others."""
        lang = self.lang
        tab = QWidget()
        form = QFormLayout(tab)
        self.stop_gap = QSpinBox()
        self.stop_gap.setRange(*(int(v) for v in STOP_GAP_RANGE))
        self.wasabi_port = QSpinBox()
        self.wasabi_port.setRange(*PORT_RANGE)
        self.wasabi_port.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.coordinator = QLineEdit()
        self.coordinator.setPlaceholderText(tr("set_coordinator_hint", lang))
        for box in (self.stop_gap, self.wasabi_port):
            box.valueChanged.connect(self._fees_changed)
        self.coordinator.editingFinished.connect(self._fees_changed)
        self.proxy = QLineEdit()
        self.proxy.setPlaceholderText("auto")
        self.proxy.editingFinished.connect(self._fees_changed)
        self.clearnet = QCheckBox(tr("f_clearnet_box", lang))
        self.clearnet.toggled.connect(self._fees_changed)
        if self.start.stop_gap is None:
            form.addRow(tr("f_stop_gap", lang), QLabel(tr("set_stop_gap_none", lang)))
        else:
            form.addRow(tr("f_stop_gap", lang), self.stop_gap)
            form.addRow(tr("f_proxy", lang), self.proxy)
            form.addRow(InfoRow(tr("proxy_short", lang), tr("proxy_note", lang), lang))
            if self.start.clearnet is not None:
                form.addRow(tr("f_clearnet", lang), self.clearnet)
        form.addRow(tr("set_wasabi_port", lang), self.wasabi_port)
        form.addRow(tr("set_coordinator", lang), self.coordinator)
        return tab

    def _model_tab(self) -> QWidget:
        lang = self.lang
        tab = QWidget()
        layout = QVBoxLayout(tab)
        about = QLabel(tr("set_model_about", lang))
        about.setWordWrap(True)
        layout.addWidget(about)
        values = model_values()
        table = QTableWidget(len(values), 2)
        table.setHorizontalHeaderLabels(
            [tr("set_model_col_item", lang), tr("set_model_col_value", lang)]
        )
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for row, (key, value) in enumerate(values.items()):
            if key.startswith("sens:"):
                name = tr("model_sens", lang).format(cls=key.removeprefix("sens:"))
            else:
                name = tr(f"model_{key}", lang)
            table.setItem(row, 0, QTableWidgetItem(name))
            decimals = 0 if isinstance(value, int) else 1
            shown = fmt_number(value, lang, decimals)
            table.setItem(row, 1, QTableWidgetItem(shown))
        self.model_table = table
        layout.addWidget(table, 1)
        return tab

    def _fold(self, unfolded: bool) -> None:
        self.advanced.setVisible(unfolded)
        arrow = Qt.ArrowType.DownArrow if unfolded else Qt.ArrowType.RightArrow
        self.advanced_toggle.setArrowType(arrow)

    def _add_field(self, form: QFormLayout, field: str) -> None:
        editor = _editor(field, self.lang)
        signal: Any
        if isinstance(editor, QCheckBox):
            signal = editor.toggled
        elif isinstance(editor, QComboBox):
            signal = editor.currentIndexChanged
        else:
            signal = editor.valueChanged
        signal.connect(lambda *_: self._field_changed(field))
        label = QLabel(tr(f"pref_{field}", self.lang))
        self.editors[field] = editor
        self.labels[field] = label
        form.addRow(label, editor)

    # Changes

    def pick(self, name: str) -> None:
        self._apply(lambda d: d.pick(name))

    def reset(self) -> None:
        self._apply(lambda d: d.reset())

    def set_value(self, field: str, value: Any) -> bool:
        """Change one profile field as if typed; False if refused."""
        return self._apply(lambda d: d.change(field, value))

    def _field_changed(self, field: str) -> None:
        if not self._filling:
            self.set_value(field, self._read(field))

    def _group_changed(self, cls: FounderClass) -> None:
        if not self._filling:
            group = Group(self.group_boxes[cls].currentData())
            self._apply(lambda d: d.set_group(cls, group))

    def _fees_changed(self, *_: object) -> None:
        if self._filling:
            return
        ltf = self.long_term.value()
        fee = self.remix_fee.value()

        def change(d: Draft) -> Draft:
            d = d.set_fees(
                long_term_feerate=None
                if ltf < LONG_TERM_FEERATE_RANGE[0]
                else round(ltf, 1),
                remix_fee_per_round=None if fee < REMIX_FEE_RANGE[0] else fee,
            )
            d = d.set_app(
                wasabi_port=self.wasabi_port.value(),
                coordinator=self.coordinator.text(),
            )
            if d.stop_gap is not None:
                d = d.set_stop_gap(self.stop_gap.value())
            if d.proxy is not None:
                d = d.set_network(
                    proxy=self.proxy.text() or "auto",
                    clearnet=self.clearnet.isChecked(),
                )
            return d

        self._apply(change)

    def _apply(self, change: Callable[[Draft], Draft]) -> bool:
        try:
            self.draft = change(self.draft)
        except ValueError as exc:
            error = error_text(exc, self.lang)
            self.error.setText(tr("set_rejected", self.lang).format(error=error))
            self._fill()
            return False
        self.error.clear()
        self._fill()
        return True

    def _read(self, field: str) -> Any:
        editor = self.editors[field]
        if isinstance(editor, QCheckBox):
            return editor.isChecked()
        if isinstance(editor, QComboBox):
            return CHOICES[field][0](editor.currentData())
        if field == "r1_max_p":
            return 1 / editor.value()
        if isinstance(editor, QDoubleSpinBox):
            return round(editor.value(), DECIMALS[field])
        if field == "solo_wait_blocks" and editor.value() == editor.minimum():
            return None
        return int(editor.value())

    # Showing the draft

    def _fill(self) -> None:
        """Put the draft in every control, without reacting to it."""
        self._filling = True
        try:
            d = self.draft
            prof = d.profile
            for name, button in self.profile_buttons.items():
                button.setChecked(name == d.selected)
            self.state.setText(profile_state(d, self.lang))
            self.reset_button.setEnabled(bool(d.changed))
            for field, editor in self.editors.items():
                _show(editor, field, getattr(prof, field))
                self._mark(field, field in d.changed, d.base_value(field))
            self.editors["r1_max_p"].setEnabled(prof.r1_permissive)
            for cls, box in self.group_boxes.items():
                box.setCurrentIndex(box.findData(int(d.group_of(cls))))
                default = DEFAULT_GROUPS[cls]
                self._mark(f"group:{cls.value}", d.group_of(cls) != default, default)
            ltf = d.settings.long_term_feerate
            self.long_term.setValue(self.long_term.minimum() if ltf is None else ltf)
            fee = d.settings.remix_fee_per_round
            self.remix_fee.setValue(self.remix_fee.minimum() if fee is None else fee)
            if d.stop_gap is not None:
                self.stop_gap.setValue(d.stop_gap)
            if d.proxy is not None and self.proxy.text().strip() != d.proxy:
                self.proxy.setText(d.proxy)
            self.clearnet.setChecked(bool(d.clearnet))
            self.wasabi_port.setValue(d.app.wasabi_port)
            if self.coordinator.text().strip() != (d.app.coordinator or ""):
                self.coordinator.setText(d.app.coordinator or "")
        finally:
            self._filling = False

    def _mark(self, key: str, changed: bool, default: Any) -> None:
        label = self.labels[key]
        font = label.font()
        font.setBold(changed)
        label.setFont(font)
        field = key.removeprefix("group:")
        label.setToolTip(
            tr("set_builtin_value", self.lang).format(
                value=value_text(field, default, self.lang)
            )
            if changed
            else ""
        )

    def is_marked(self, key: str) -> bool:
        """Whether a setting shows as changed (bold)."""
        return self.labels[key].font().bold()


def _editor(field: str, lang: str) -> Editor:
    if field in ("r3_enabled", "r1_permissive", "remix_mature"):
        return QCheckBox()
    if field in CHOICES:
        values, prefix = CHOICES[field]
        box = QComboBox()
        for value in values:
            box.addItem(tr(f"{prefix}{value.value}", lang), value.value)
        return box
    if field == "r1_max_p":
        spin = QSpinBox()
        low, high = CUSTOM_RANGES["r1_max_p"]
        spin.setRange(denominator(high), denominator(low))
        spin.setPrefix("1/")
        return spin
    low, high = CUSTOM_RANGES.get(field) or EXTRA_RANGES[field]
    if field == "solo_wait_blocks":
        # One step below the range stands for None: no limit.
        spin = QSpinBox()
        spin.setRange(int(low) - 1, int(high))
        spin.setSpecialValueText(tr("set_wait_forever", lang))
        spin.setGroupSeparatorShown(True)
        return spin
    if field in INT_FIELDS:
        spin = QSpinBox()
        spin.setRange(int(low), int(high))
        spin.setGroupSeparatorShown(True)
        return spin
    double = QDoubleSpinBox()
    double.setDecimals(DECIMALS[field])
    double.setRange(low, high)
    double.setSingleStep(0.1 if DECIMALS[field] else 1)
    return double


def _show(editor: Editor, field: str, value: Any) -> None:
    if isinstance(editor, QCheckBox):
        editor.setChecked(bool(value))
    elif isinstance(editor, QComboBox):
        editor.setCurrentIndex(editor.findData(CHOICES[field][0](value).value))
    elif field == "r1_max_p":
        editor.setValue(denominator(value))
    elif isinstance(editor, QSpinBox) and value is None:
        editor.setValue(editor.minimum())  # solo_wait_blocks without a limit
    else:
        editor.setValue(value)
