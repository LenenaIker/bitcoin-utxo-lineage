"""Shared fixtures."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def empty_terminal_password(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """pytest has no terminal: ``tgc`` gets an empty password where it would
    ask on one. Tests marked ``real_terminal`` see the real behaviour, and
    ``--password-stdin`` is always real."""
    if "real_terminal" in request.keywords:
        return
    monkeypatch.setattr("thegreycow.cli.common._tty_password", lambda prompt: "")
