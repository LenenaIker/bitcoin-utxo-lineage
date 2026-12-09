"""Spanish help of tgc (characterization finding 7, Session 32)."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from thegreycow.cli import _parser, main
from thegreycow.cli.help_es import ARGPARSE_ES, HELP_ES, help_texts


def test_every_help_text_has_its_spanish_one() -> None:
    texts = help_texts(_parser("en"))
    assert [t for t in texts if t not in HELP_ES] == []
    # And no translation is left over from a text that is gone.
    assert [t for t in HELP_ES if t not in texts] == []


def test_the_spanish_parser_has_no_english_help_left() -> None:
    english = set(HELP_ES) - set(HELP_ES.values())
    assert not set(help_texts(_parser("es"))) & english


def test_argparse_writes_its_errors_in_the_language_asked(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for argv, expected in (
        (["eval", "x"], "faltan estos argumentos obligatorios: --coins"),
        (["eval", "x", "--lang", "en"], "the following arguments are required"),
        (["eval", "x", "--lang=en"], "the following arguments are required"),
    ):
        with pytest.raises(SystemExit):
            main(argv)
        assert expected in capsys.readouterr().err
    # The texts of argparse are put back after each run.
    assert getattr(argparse, "_")("usage: ") == "usage: "  # noqa: B009


def test_argparse_texts_are_its_own() -> None:
    """Each key is a text argparse really writes: a typo would never match."""
    source = Path(argparse.__file__).read_text(encoding="utf-8")
    missing = [t for t in ARGPARSE_ES if repr(t)[1:-1] not in source]
    assert missing == []
