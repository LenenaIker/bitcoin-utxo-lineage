"""What the wheel and the sdist may hold (scripts/dist.sh check).

Usage: python -I scripts/dist_contents.py WHEEL SDIST
"""

from __future__ import annotations

import sys
import tarfile
import zipfile
from pathlib import PurePosixPath

LICENSES = {"LICENSE", "NOTICE"}

SDIST_TOP = {
    "src",
    "tests",
    "examples",
    "sim",
    "regtest",
    "LICENSE",
    "NOTICE",
    "README.md",
    "CHANGELOG.md",
    "uv.lock",
    "build-constraints.txt",
    "pyproject.toml",
    ".gitignore",
    "PKG-INFO",
}
"""The only top-level entries: the closed list of pyproject.toml plus what
hatchling always adds."""

SDIST_NEVER = ("tests/integration", "tests/chains.py", "sim/results", "sim/bench")

SDIST_REGTEST = {"regtest/results/results.json", "regtest/results-v1.0/results.json"}
"""From regtest/, only the measured results the unit tests compare with."""


def check_wheel(path: str) -> list[str]:
    bad = []
    with zipfile.ZipFile(path) as wheel:
        names = wheel.namelist()
    dist_info = {n.split("/")[0] for n in names if ".dist-info/" in n}
    if len(dist_info) != 1:
        bad.append(f"wheel: expected one dist-info, got {sorted(dist_info)}")
    licenses = {PurePosixPath(n).name for n in names if ".dist-info/licenses/" in n}
    if licenses != LICENSES:
        bad.append(f"wheel: licenses {sorted(licenses)}, expected {sorted(LICENSES)}")
    for name in names:
        top = name.split("/")[0]
        if top in dist_info:
            continue
        if top != "thegreycow":
            bad.append(f"wheel: {name} is outside the package")
        elif "__pycache__" in name or name.endswith((".pyc", ".pyo")):
            bad.append(f"wheel: {name} is a compiled file")
    if not any(n.startswith("thegreycow/examples/") for n in names):
        bad.append("wheel: the examples (tests/scenarios) are missing")
    return bad


def _sdist_allows(name: str) -> bool:
    if name.startswith(SDIST_NEVER) or "__pycache__" in name:
        return False
    if name.startswith("regtest/"):
        return name in SDIST_REGTEST or any(
            r.startswith(name + "/") for r in SDIST_REGTEST
        )
    return True


def check_sdist(path: str) -> list[str]:
    bad = []
    with tarfile.open(path) as sdist:
        names = [m.name for m in sdist.getmembers()]
    roots = {n.split("/")[0] for n in names}
    if len(roots) != 1:
        return [f"sdist: expected one root folder, got {sorted(roots)}"]
    inner = [n.split("/", 1)[1] for n in names if "/" in n]
    tops = {n.split("/")[0] for n in inner}
    if extra := tops - SDIST_TOP:
        bad.append(f"sdist: unexpected entries {sorted(extra)}")
    if missing := {"src", "tests", "LICENSE", "NOTICE"} - tops:
        bad.append(f"sdist: missing {sorted(missing)}")
    for name in inner:
        if not _sdist_allows(name):
            bad.append(f"sdist: {name} should not be there")
    return bad


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    bad = check_wheel(argv[0]) + check_sdist(argv[1])
    for line in bad:
        print(line, file=sys.stderr)
    if not bad:
        print("dist-check: wheel and sdist hold what they should")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
