"""Desktop interface (Qt, PySide6). Periphery: it reaches the core only
through ``thegreycow.core``, and the core never imports it. Qt is the
optional ``gui`` extra, so nothing here is imported unless a window opens."""

QT_MODULES = ("PySide6", "shiboken6")
