"""Dialogs of the assumptions editor.

They only collect parameters; ``DemoWindow`` applies them through
``DemoSession``, which builds the transaction with the core
(``thegreycow.core.add_*``) and checks the result."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from thegreycow.core import ORIGIN_CLASSES, FounderClass, fmt_number
from thegreycow.gui.common import ok_cancel
from thegreycow.gui.strings import tr

MAX_SATS = 2_100_000_000


@dataclass(frozen=True)
class DepositSpec:
    amount: int
    cls: FounderClass | None
    provider: str | None


@dataclass(frozen=True)
class RoundSpec:
    denomination: int
    own_outputs: int
    k: int
    foreign_inputs: int
    fee: int
    coordinator: str | None
    remixed: int
    """Foreign inputs that are foreign equal outputs of the round that made
    the first chosen coin (a remix)."""


@dataclass(frozen=True)
class PaymentSpec:
    amount: int
    fee: int
    address: str | None


@dataclass(frozen=True)
class ConsolidationSpec:
    fee: int


def _spin(low: int, high: int, value: int) -> QSpinBox:
    box = QSpinBox()
    box.setRange(low, high)
    box.setValue(value)
    box.setGroupSeparatorShown(True)
    return box


class _Dialog(QDialog):
    def __init__(self, title: str, lang: str, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.lang = lang
        self.setWindowTitle(title)
        self.form = QFormLayout()
        layout = QVBoxLayout(self)
        layout.addLayout(self.form)
        layout.addWidget(ok_cancel(self))

    def row(self, key: str, widget: QWidget) -> None:
        self.form.addRow(tr(key, self.lang), widget)


def _text(edit: QLineEdit) -> str | None:
    return edit.text().strip() or None


class DepositDialog(_Dialog):
    def __init__(self, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(tr("edit_deposit", lang), lang, parent)
        self.amount = _spin(1, MAX_SATS, 100_000)
        self.cls = QComboBox()
        # Qt keeps a StrEnum as plain text: store the value, convert back.
        self.cls.addItem(tr("unlabelled", lang), "")
        for c in ORIGIN_CLASSES:
            self.cls.addItem(c.value, c.value)
        self.provider = QLineEdit()
        self.row("f_amount", self.amount)
        self.row("f_class", self.cls)
        self.row("f_provider", self.provider)

    def spec(self) -> DepositSpec:
        value = str(self.cls.currentData() or "")
        return DepositSpec(
            self.amount.value(),
            FounderClass(value) if value else None,
            _text(self.provider),
        )


class RoundDialog(_Dialog):
    def __init__(self, lang: str, total: int, parent: QWidget | None = None) -> None:
        super().__init__(tr("edit_round", lang), lang, parent)
        self.denomination = _spin(1, MAX_SATS, max(1, min(total, 100_000)))
        self.own_outputs = _spin(1, 1000, 1)
        self.k = _spin(2, 100_000, 50)
        self.foreign_inputs = _spin(1, 100_000, 40)
        self.fee = _spin(0, MAX_SATS, 0)
        self.coordinator = QLineEdit()
        self.remixed = _spin(0, 100_000, 0)
        self.row("f_denomination", self.denomination)
        self.row("f_own_outputs", self.own_outputs)
        self.row("f_k", self.k)
        self.row("f_foreign_inputs", self.foreign_inputs)
        self.row("f_remixed", self.remixed)
        self.row("f_fee", self.fee)
        self.row("f_coordinator", self.coordinator)
        self.total = total
        self.change = QLabel()
        self.form.addRow(self.change)
        for box in (self.denomination, self.own_outputs, self.fee):
            box.valueChanged.connect(self._show_change)
        self._show_change()

    def change_left(self) -> int:
        """Inputs less the equal outputs and the fee: the round's change."""
        own = self.own_outputs.value() * self.denomination.value()
        return self.total - own - self.fee.value()

    def _show_change(self, *_: object) -> None:
        lang, left = self.lang, self.change_left()
        if left < 0:
            text = tr("round_short", lang).format(missing=fmt_number(-left, lang))
        elif left == 0:
            text = tr("round_no_change", lang)
        else:
            text = tr("round_change", lang).format(change=fmt_number(left, lang))
        self.change.setText(text)

    def spec(self) -> RoundSpec:
        return RoundSpec(
            self.denomination.value(),
            self.own_outputs.value(),
            self.k.value(),
            self.foreign_inputs.value(),
            self.fee.value(),
            _text(self.coordinator),
            self.remixed.value(),
        )


class PaymentDialog(_Dialog):
    def __init__(self, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(tr("edit_payment", lang), lang, parent)
        self.amount = _spin(1, MAX_SATS, 50_000)
        self.fee = _spin(0, MAX_SATS, 0)
        self.address = QLineEdit()
        self.row("f_amount", self.amount)
        self.row("f_fee", self.fee)
        self.row("f_address", self.address)

    def spec(self) -> PaymentSpec:
        return PaymentSpec(self.amount.value(), self.fee.value(), _text(self.address))


class ConsolidationDialog(_Dialog):
    def __init__(self, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(tr("edit_consolidation", lang), lang, parent)
        self.fee = _spin(0, MAX_SATS, 0)
        self.row("f_fee", self.fee)

    def spec(self) -> ConsolidationSpec:
        return ConsolidationSpec(self.fee.value())
