"""Errors of the periphery worded for the user in either language.
Periphery: the core returns findings, not errors to show."""

from __future__ import annotations

from typing import Any

from thegreycow.core import message


class LocalizedError(Exception):
    """A user error as a message key and its fields; ``text(lang)`` is the
    sentence. ``str()`` is the English text, unless a subclass keeps
    something else there (``_plain``)."""

    def __init__(self, key: str, **fields: Any) -> None:
        super().__init__(self._plain(key, fields))
        self.key = key
        self.fields = fields

    @staticmethod
    def _plain(key: str, fields: dict[str, Any]) -> str:
        return message(key, "en", **fields)

    def text(self, lang: str) -> str:
        return message(self.key, lang, **self.fields)
