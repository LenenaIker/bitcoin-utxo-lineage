"""Files only the user can read."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from thegreycow.files import create_private, make_private_dir, write_private
from thegreycow.store import Store


def mode(path: Path) -> int:
    return path.stat().st_mode & 0o777


@pytest.fixture(autouse=True)
def open_umask() -> object:
    """A permissive umask, as on many desktops, so the modes are ours."""
    old = os.umask(0o022)
    yield
    os.umask(old)


def test_new_files_are_private(tmp_path: Path) -> None:
    write_private(tmp_path / "a.psbt", "cHNidP8=\n", encoding="ascii")
    assert mode(tmp_path / "a.psbt") == 0o600
    assert (tmp_path / "a.psbt").read_text() == "cHNidP8=\n"
    create_private(tmp_path / "b.psbt")
    assert mode(tmp_path / "b.psbt") == 0o600


def test_an_existing_file_keeps_its_mode(tmp_path: Path) -> None:
    path = tmp_path / "w.yaml"
    path.write_text("old")
    path.chmod(0o644)
    write_private(path, "new")
    assert path.read_text() == "new" and mode(path) == 0o644


def test_data_directories_are_private(tmp_path: Path) -> None:
    make_private_dir(tmp_path / "a" / "b")
    assert mode(tmp_path / "a" / "b") == 0o700  # the folder itself, not its parents
    with Store.open_dir(tmp_path / "data"):
        pass
    assert mode(tmp_path / "data") == 0o700
