"""The core boundary.

The periphery is declared here and everything else in the package is core,
so a new module is watched without adding it anywhere. The core imports
only the standard library and other core modules; the periphery reaches the
core only through ``thegreycow.core``.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import textwrap
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest

import thegreycow
from thegreycow import core

PACKAGE = "thegreycow"
SRC = Path(thegreycow.__file__).parent

PERIPHERY = frozenset(
    {
        "cli",
        "gui",
        "sync",
        "psbt",
        "store",
        "wallet_file",
        "bip329",
        "examples",
        "datadir",
        "wasabi_rpc",
        "accounts",
        "bdkstate",
        "cutdata",
        "revdata",
        "cbf",
        "net",
        "files",
        "errors",
    }
)
"""Top-level modules or subpackages outside the core."""

FACADE = f"{PACKAGE}.core"
RULES = f"{PACKAGE}.rules"

BLOCKED_IN_ISOLATION = ("bdkpython", "yaml", "sqlite3", "_sqlite3", "PySide6")
"""Libraries the core must import without (the isolated import test)."""


@dataclass(frozen=True)
class Import:
    module: str
    """The importing module, e.g. ``thegreycow.rules.base``."""
    target: str
    """The imported module, e.g. ``thegreycow.domain``."""
    line: int


def module_name(path: Path) -> str:
    parts = path.relative_to(SRC.parent).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def is_package(path: Path) -> bool:
    return path.name == "__init__.py"


def modules() -> dict[str, Path]:
    paths = (p for p in sorted(SRC.rglob("*.py")) if "__pycache__" not in p.parts)
    return {module_name(p): p for p in paths}


def is_periphery(module: str) -> bool:
    parts = module.split(".")
    return len(parts) > 1 and parts[1] in PERIPHERY


def resolve(module: str, path: Path, level: int, name: str | None) -> str:
    """Absolute name of a relative import made inside ``module``."""
    base = module.split(".")
    if not is_package(path):
        base = base[:-1]
    if level > 1:
        base = base[: -(level - 1)]
    return ".".join([*base, name] if name else base)


def imports_of(module: str, path: Path) -> list[Import]:
    """Every import in the file, including those inside functions and
    ``TYPE_CHECKING`` blocks. ``from pkg import sub`` also counts ``pkg.sub``
    when ``sub`` is a module of this package."""
    known = modules()
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [Import(module, a.name, node.lineno) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            target = node.module or ""
            if node.level:
                target = resolve(module, path, node.level, node.module)
            found.append(Import(module, target, node.lineno))
            for alias in node.names:
                sub = f"{target}.{alias.name}"
                if sub in known:
                    found.append(Import(module, sub, node.lineno))
    return found


def is_stdlib(target: str) -> bool:
    return target.split(".")[0] in sys.stdlib_module_names or target == "__future__"


def in_package(target: str) -> bool:
    return target == PACKAGE or target.startswith(PACKAGE + ".")


def test_periphery_modules_exist() -> None:
    """A typo in PERIPHERY would silently move a module into the core."""
    top = {name.split(".")[1] for name in modules() if "." in name}
    missing = PERIPHERY - top - {"gui"}  # gui arrives in step 3
    assert not missing


def test_core_imports_only_stdlib_and_core() -> None:
    bad = []
    for module, path in modules().items():
        if is_periphery(module):
            continue
        for imp in imports_of(module, path):
            if in_package(imp.target):
                if is_periphery(imp.target):
                    bad.append(imp)
            elif not is_stdlib(imp.target):
                bad.append(imp)
    assert not bad, "\n".join(f"{i.module}:{i.line} imports {i.target}" for i in bad)


NETWORK_STDLIB = frozenset(
    {
        "socket",
        "socketserver",
        "ssl",
        "selectors",
        "asyncio",
        "http",
        "urllib",
        "ftplib",
        "smtplib",
        "poplib",
        "imaplib",
        "xmlrpc",
        "webbrowser",
        "subprocess",
        "multiprocessing",
        "ctypes",
    }
)
"""Standard modules that reach the network or other processes (or load
native code that could): none of them in the core."""


def test_core_has_no_network() -> None:
    bad = []
    for module, path in modules().items():
        if is_periphery(module):
            continue
        for imp in imports_of(module, path):
            if imp.target.split(".")[0] in NETWORK_STDLIB:
                bad.append(imp)
    assert not bad, "\n".join(f"{i.module}:{i.line} imports {i.target}" for i in bad)


def test_periphery_reaches_core_only_through_facade() -> None:
    bad = []
    for module, path in modules().items():
        if not is_periphery(module):
            continue
        for imp in imports_of(module, path):
            if not in_package(imp.target) or imp.target in (PACKAGE, FACADE):
                continue
            if not is_periphery(imp.target):
                bad.append(imp)
    assert not bad, "\n".join(f"{i.module}:{i.line} imports {i.target}" for i in bad)


def test_facade_exports_resolve() -> None:
    assert len(core.__all__) == len(set(core.__all__))
    for name in core.__all__:
        assert hasattr(core, name), name


def test_core_imports_in_isolation() -> None:
    """The core imports with BDK, YAML, SQLite and Qt unavailable, and pulls
    in no peripheral module (catches imports made at run time too)."""
    script = textwrap.dedent(
        f"""
        import importlib.abc, sys

        BLOCKED = {BLOCKED_IN_ISOLATION!r}

        class Block(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in BLOCKED:
                    raise ImportError("blocked: " + name)
                return None

        sys.meta_path.insert(0, Block())
        import thegreycow.core

        periphery = {sorted(PERIPHERY)!r}
        loaded = sorted(
            m for m in sys.modules
            if m.startswith("thegreycow.") and m.split(".")[1] in periphery
        )
        assert not loaded, loaded
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


SIM = Path(__file__).resolve().parents[2] / "sim" / "tgcsim"
"""The usage simulator: out of
the wheel, a client of the core like the CLI."""


SIM_THIRD_PARTY = {
    "footprint.py": {"numpy", "sklearn"},
    "linking.py": {"numpy", "sklearn"},
}
"""Third parties allowed per module: the footprint study's analyst, in the
"sim" dependency group."""


def test_simulator_reaches_thegreycow_only_through_facade() -> None:
    """``tgcsim`` imports the standard library, itself and ``thegreycow.core``,
    nothing else: no internal module, no periphery and no third party, save
    NumPy and scikit-learn in the footprint study's modules."""
    files = sorted(p for p in SIM.rglob("*.py") if "__pycache__" not in p.parts)
    assert files, SIM
    bad = []
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                targets = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:  # relative: inside tgcsim
                    continue
                targets = [node.module or ""]
            else:
                continue
            for target in targets:
                top = target.split(".")[0]
                if top == "tgcsim" or is_stdlib(target) or target == FACADE:
                    continue
                if top in SIM_THIRD_PARTY.get(path.name, set()):
                    continue
                bad.append(f"{path.name}:{node.lineno} imports {target}")
    assert not bad, "\n".join(bad)


def test_simulator_is_not_in_the_wheel() -> None:
    """The wheel ships the ``src/thegreycow`` package and the examples it
    force-includes; nothing under ``sim``."""
    pyproject = tomllib.loads(
        (SIM.parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    wheel = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert "packages" not in wheel
    assert not any(str(k).startswith("sim") for k in wheel["force-include"])


@pytest.mark.parametrize(
    ("module", "path", "level", "name", "expected"),
    [
        ("thegreycow.rules.base", Path("base.py"), 1, "spend", f"{RULES}.spend"),
        ("thegreycow.rules", Path("__init__.py"), 1, "base", f"{RULES}.base"),
        ("thegreycow.rules.base", Path("base.py"), 2, "store", "thegreycow.store"),
    ],
)
def test_resolve_relative_imports(
    module: str, path: Path, level: int, name: str, expected: str
) -> None:
    assert resolve(module, path, level, name) == expected
