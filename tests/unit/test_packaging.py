"""Packaging and licenses. The builds themselves are compared by make dist-check;
this checks what they rely on."""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import sqlcipher3

import thegreycow

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(thegreycow.__file__).parent
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
CONSTRAINTS = (ROOT / "build-constraints.txt").read_text(encoding="utf-8")

LGPL_QT = frozenset({"QtCore", "QtGui", "QtWidgets"})
"""The Qt modules the app may import. pyside6-essentials also ships modules
that are GPL-only outside a commercial licence; none of them may slip in."""

REVIEWED_SQLCIPHER = "4.19.0 community"
REVIEWED_OPENSSL = "OpenSSL 3.6.0 1 Oct 2025"
"""What sqlcipher3 links in. A new sqlcipher3 that changes them fails here:
update the expected values."""


def _pins() -> dict[str, str]:
    return dict(re.findall(r"^([A-Za-z0-9_.-]+)==(\S+)", CONSTRAINTS, re.MULTILINE))


def test_build_backend_is_pinned_as_in_the_constraints() -> None:
    requires = PYPROJECT["build-system"]["requires"]
    assert len(requires) == 1
    name, version = requires[0].split("==")
    assert _pins()[name] == version


def test_every_build_constraint_has_a_hash() -> None:
    blocks = re.split(r"^(?=[A-Za-z0-9_.-]+==)", CONSTRAINTS, flags=re.MULTILINE)
    pinned = [b for b in blocks if "==" in b.split("\n")[0]]
    assert len(pinned) == len(_pins()) >= 2
    assert all("--hash=sha256:" in b for b in pinned)


def test_notice_ships_with_the_license() -> None:
    assert PYPROJECT["project"]["license-files"] == ["LICENSE", "NOTICE"]
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert notice.startswith("TheGreyCow\nCopyright ")
    assert "Apache License, Version 2.0" in notice


def test_sdist_list_names_existing_paths() -> None:
    sdist = PYPROJECT["tool"]["hatch"]["build"]["targets"]["sdist"]
    missing = [p for p in sdist["only-include"] if not (ROOT / p).exists()]
    assert not missing


def test_the_app_imports_only_lgpl_qt_modules() -> None:
    found: dict[str, set[str]] = {}
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and not node.level:
                names = [node.module or ""]
                if node.module == "PySide6":
                    names = [f"PySide6.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            for name in names:
                parts = name.split(".")
                if parts[0] == "PySide6" and len(parts) > 1:
                    found.setdefault(parts[1], set()).add(path.name)
    assert found
    assert set(found) <= LGPL_QT, {m: found[m] for m in set(found) - LGPL_QT}


def test_sqlcipher_links_the_reviewed_openssl() -> None:
    db = sqlcipher3.connect(":memory:")
    try:
        db.execute("PRAGMA key = 'x'")
        version = db.execute("PRAGMA cipher_version").fetchone()[0]
        provider = db.execute("PRAGMA cipher_provider_version").fetchone()[0]
    finally:
        db.close()
    assert (version, provider) == (REVIEWED_SQLCIPHER, REVIEWED_OPENSSL)


def test_the_version_comes_from_pyproject_only() -> None:
    # pyproject.toml is the only source; the package reads it back from
    # the installed metadata.
    assert thegreycow.__version__ == PYPROJECT["project"]["version"]
    init = (SRC / "__init__.py").read_text(encoding="utf-8")
    assert not re.search(r'__version__ = "\d+\.\d', init), "a number written by hand"


def test_the_changelog_has_a_section_for_what_is_not_released() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [Unreleased]" in changelog
    assert "### Model changes" in changelog
