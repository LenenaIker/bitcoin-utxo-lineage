"""What Qt would leave behind about the user's files.

- The desktop's own file dialog (GTK on GNOME) adds every file it opens or
  saves to ``~/.local/share/recently-used.xbel``: the paths of wallet files,
  PSBTs and label exports. Qt's own dialog is used instead.
- Qt's dialog keeps the last folder and its history in
  ``~/.config/QtProject.conf``. Qt's user settings go to a folder of this
  process that is removed when it ends; the app keeps nothing there.
"""

from __future__ import annotations

import atexit
import shutil
import tempfile

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog, QWidget

OPTIONS = QFileDialog.Option.DontUseNativeDialog

_redirected: list[str] = []


def keep_qt_settings_private() -> str:
    """Send Qt's user settings to a throwaway folder; call before the
    ``QApplication``. Returns the folder (the same one on later calls)."""
    if not _redirected:
        folder = tempfile.mkdtemp(prefix="tgc-qt-")
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
        for fmt in (QSettings.Format.NativeFormat, QSettings.Format.IniFormat):
            QSettings.setPath(fmt, QSettings.Scope.UserScope, folder)
        _redirected.append(folder)
    return _redirected[0]


def open_file(parent: QWidget, title: str, filters: str) -> str:
    name, _ = QFileDialog.getOpenFileName(parent, title, "", filters, "", OPTIONS)
    return name


def save_file(parent: QWidget, title: str, filters: str) -> str:
    name, _ = QFileDialog.getSaveFileName(parent, title, "", filters, "", OPTIONS)
    return name
