"""Small pieces every part of the window uses: short ids, bullets, error
text, the OK/Cancel box, row selection in a table, starting Qt
and the "i" button that holds a long explanation."""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QPoint, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QStyle,
    QToolButton,
    QWhatsThis,
    QWidget,
)

from thegreycow.errors import LocalizedError
from thegreycow.gui.privacy import keep_qt_settings_private

_TXID = re.compile(r"(?<![0-9a-f])([0-9a-f]{8})[0-9a-f]{56}(?![0-9a-f])")


def short_ids(text: str) -> str:
    """``text`` with every txid shortened as ``short`` does, for the core's
    sentences (which keep full ids for the CLI, to copy into commands)."""
    return _TXID.sub(r"\1…", text)


def short(ref: str) -> str:
    """A txid or txid:vout shortened for a box; scenario ids are short."""
    txid, sep, vout = ref.rpartition(":")
    if not sep:
        txid, vout = ref, ""
    if len(txid) <= 12:
        return ref
    return f"{txid[:8]}…{sep}{vout}"


def bullet(line: str) -> str:
    """One of the core's lines (indented, or as "  - reason") as a bullet."""
    text = line.strip()
    return f"• {text.removeprefix('- ')}"


def error_text(exc: Exception, lang: str) -> str:
    if isinstance(exc, LocalizedError):
        return exc.text(lang)
    return str(exc)


def ok_cancel(dialog: QDialog) -> QDialogButtonBox:
    """The OK and Cancel buttons, in the order of the system, wired to the
    dialog."""
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    return buttons


def text_view() -> QPlainTextEdit:
    view = QPlainTextEdit()
    view.setReadOnly(True)
    return view


def selected_rows(view: QAbstractItemView) -> list[int]:
    """The selected rows of a table, top to bottom."""
    return sorted({i.row() for i in view.selectionModel().selectedRows()})


def select_rows(view: QAbstractItemView, rows: Sequence[int]) -> None:
    """Select exactly these rows, in one change (one ``selectionChanged``),
    and make the last one current."""
    model = view.model()
    selection = QItemSelection()
    for r in rows:
        selection.select(model.index(r, 0), model.index(r, model.columnCount() - 1))
    flags = QItemSelectionModel.SelectionFlag
    chosen = view.selectionModel()
    if rows:
        chosen.setCurrentIndex(model.index(rows[-1], 0), flags.NoUpdate)
    chosen.select(selection, flags.ClearAndSelect | flags.Rows)


def start_qt() -> QApplication:
    keep_qt_settings_private()
    app = QApplication.instance()
    return app if isinstance(app, QApplication) else QApplication(sys.argv[:1])


def show(app: QApplication, window: QMainWindow) -> int:
    window.resize(1200, 700)
    window.show()
    return int(app.exec())


INFO_NAME = {"es": "Más información", "en": "More information"}


class InfoButton(QToolButton):
    """An "i": its text shows when the pointer rests on it, and stays open
    when it is clicked or pressed with Space, until a click or Escape. The
    keyboard reaches it, which a plain tooltip does not."""

    def __init__(self, text: str, lang: str) -> None:
        super().__init__()
        self.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxInformation)
        )
        self.setIconSize(QSize(16, 16))
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(INFO_NAME[lang])
        self.set_text(text)
        self.clicked.connect(self.show_text)

    def set_text(self, text: str) -> None:
        self.text_ = text
        self.setToolTip(text)
        self.setAccessibleDescription(text)

    def show_text(self) -> None:
        QWhatsThis.showText(
            self.mapToGlobal(QPoint(0, self.height())), self.text_, self
        )


class InfoRow(QWidget):
    """A one-line summary that stays in sight, and its "i" with the rest."""

    def __init__(self, summary: str, text: str, lang: str) -> None:
        super().__init__()
        self.summary = QLabel(summary)
        self.summary.setWordWrap(True)
        self.info = InfoButton(text, lang)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.summary, 1)
        row.addWidget(self.info, 0, Qt.AlignmentFlag.AlignTop)

    def set_texts(self, summary: str, text: str) -> None:
        """``text`` empty: only the summary, without the "i"."""
        self.summary.setText(summary)
        self.info.set_text(text)
        self.info.setVisible(bool(text))

    def text(self) -> str:
        """Everything it says, summary first."""
        return f"{self.summary.text()} {self.info.text_}"
