"""The public manual (docs/manual) stays in step with the code, without
needing Zensical: its reference pages and
navigation follow ``thegreycow.core.__all__``, every page is in the
navigation, and the public docstrings do not send a reader to documents
that only exist in the repository."""

from __future__ import annotations

import importlib.util
import inspect
import re
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

from thegreycow import core

ROOT = Path(__file__).resolve().parents[2]
MANUAL = ROOT / "docs" / "manual"

if not (ROOT / "scripts" / "manual.py").exists():
    # The sdist carries the tests but not the manual nor its script.
    pytest.skip("the manual is not in this source tree", allow_module_level=True)


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "manual_script", ROOT / "scripts" / "manual.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up
    spec.loader.exec_module(module)
    return module


manual = _load_script()


def test_the_reference_pages_follow_core() -> None:
    on_disk = {
        p.name: p.read_text(encoding="utf-8")
        for p in (MANUAL / "reference").glob("*.md")
    }
    assert on_disk == manual.expected(), "run: python -I scripts/manual.py reference"


def test_the_reference_navigation_follows_core() -> None:
    config = (ROOT / "zensical.toml").read_text(encoding="utf-8")
    assert manual.current_nav_block(config) == manual.nav_block(), (
        "run: python -I scripts/manual.py reference"
    )


def test_the_footer_says_the_version_of_pyproject() -> None:
    config = (ROOT / "zensical.toml").read_text(encoding="utf-8")
    assert manual.current_copyright_line(config) == manual.copyright_line(), (
        "run: python -I scripts/manual.py reference"
    )


def test_the_reference_lists_every_public_name_once() -> None:
    names = [n for s in manual.sections(manual.CORE.read_text()) for n in s.names]
    assert names == list(core.__all__)


def _nav_paths(entries: list[object]) -> list[str]:
    paths: list[str] = []
    for entry in entries:
        if isinstance(entry, str):
            paths.append(entry)
        elif isinstance(entry, dict):
            for value in entry.values():
                paths += _nav_paths(value if isinstance(value, list) else [value])
    return paths


def test_every_page_is_in_the_navigation_and_exists() -> None:
    config = tomllib.loads((ROOT / "zensical.toml").read_text(encoding="utf-8"))
    nav = _nav_paths(config["project"]["nav"])
    pages = sorted(str(p.relative_to(MANUAL)) for p in MANUAL.rglob("*.md"))
    assert sorted(nav) == pages
    assert len(nav) == len(set(nav))


INTERNAL = re.compile(
    r"docs/|historial|plan-[\w.-]+\.md|\bdecision \d|\b[a-z_]+\.py\b|"
    r"Máxima privacidad|Por defecto|Ahorro"
)
"""What only makes sense with the repository at hand, or in Spanish."""


def _public_docstrings() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for name in core.__all__:
        obj = getattr(core, name)
        if not (inspect.isclass(obj) or inspect.isfunction(obj)):
            continue
        found.append((name, obj.__doc__ or ""))
        if inspect.isclass(obj):
            for attr, member in vars(obj).items():
                if attr.startswith("_"):
                    continue
                doc = getattr(member, "__doc__", None)
                if callable(member) or isinstance(
                    member, (classmethod, staticmethod, property)
                ):
                    found.append((f"{name}.{attr}", doc or ""))
    return found


def test_public_docstrings_do_not_cite_internal_documents() -> None:
    cited = [name for name, doc in _public_docstrings() if INTERNAL.search(doc)]
    assert cited == []


@pytest.mark.parametrize(
    ("html", "loads"),
    [
        ('<script src="https://cdn.example.org/a.js"></script>', True),
        ('<link rel="stylesheet" href="//fonts.example.org/css">', True),
        ('<link rel="preconnect" href="https://fonts.example.org">', True),
        ('<img src="HTTP://example.org/x.svg">', True),
        ('<script src="../assets/javascripts/bundle.js"></script>', False),
        ('<link rel="stylesheet" href="assets/main.css">', False),
        ('<link rel="canonical" href="https://example.org/">', False),
        ('<a href="https://bitcoin.org">a link</a>', False),
    ],
)
def test_the_site_check_finds_what_loads_from_elsewhere(
    tmp_path: Path, html: str, loads: bool
) -> None:
    (tmp_path / "page").mkdir()
    (tmp_path / "page" / "index.html").write_text(f"<html><head>{html}</head></html>")
    assert bool(manual.external_loads(tmp_path)) is loads
