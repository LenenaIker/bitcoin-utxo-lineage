"""Characterization tests: outputs fixed once and compared on every run.

The outputs live in ``tests/golden``. A test compares what the code gives
now with the stored file; ``TGC_GOLDEN=update`` rewrites the files instead.
A change of model has to regenerate them on purpose, and the diff shows what
moved. Only what does not belong to the program is normalized (temporary
paths), and each test says so.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import fields, is_dataclass
from enum import Enum
from fractions import Fraction
from pathlib import Path
from typing import Any

GOLDEN = Path(__file__).parent / "golden"
UPDATE = os.environ.get("TGC_GOLDEN") == "update"


def check(name: str, text: str) -> None:
    """Compare ``text`` with ``tests/golden/<name>``, or write it with
    ``TGC_GOLDEN=update``."""
    path = GOLDEN / name
    if UPDATE:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return
    assert path.exists(), f"{path} is missing: run with TGC_GOLDEN=update"
    expected = path.read_text(encoding="utf-8")
    if text != expected:
        # A short diff in the failure: the first lines that differ.
        got, want = text.splitlines(), expected.splitlines()
        for i, (a, b) in enumerate(zip(got, want, strict=False)):
            if a != b:
                raise AssertionError(
                    f"{name}, line {i + 1}:\n  stored: {b!r}\n  now:    {a!r}"
                )
        raise AssertionError(f"{name}: {len(want)} lines stored, {len(got)} lines now")


def run_main(
    main: Callable[[Sequence[str]], int],
    argv: Sequence[str],
    replace: Mapping[str, str],
    *,
    stdin: str | None = None,
) -> str:
    """One call of a command line, as a block of a golden file: the command,
    its exit status, standard output and standard error. ``replace`` maps
    temporary paths to fixed names, in the command and in the output."""
    out, err = io.StringIO(), io.StringIO()
    old_stdin = None
    if stdin is not None:
        import sys

        old_stdin, sys.stdin = sys.stdin, io.StringIO(stdin)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code: int | str | None = main(list(argv))
            except SystemExit as exc:  # argparse: --help and usage errors
                code = exc.code
    finally:
        if old_stdin is not None:
            import sys

            sys.stdin = old_stdin
    block = "$ tgc " + " ".join(argv) + f"\nexit {code}\n"
    block += "--- stdout\n" + out.getvalue()
    if err.getvalue():
        block += "--- stderr\n" + err.getvalue()
    for old, new in replace.items():
        block = block.replace(old, new)
    return block + "\n"


def plain(value: Any) -> Any:
    """A result of the core as plain JSON data: dataclasses as mappings in
    field order, enums by value, fractions as text, sets sorted."""
    if is_dataclass(value) and not isinstance(value, type):
        out = {f.name: plain(getattr(value, f.name)) for f in fields(value)}
        return {"_type": type(value).__name__, **out}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Fraction):
        return str(value)
    if isinstance(value, Mapping):
        return {str(plain(k)): plain(v) for k, v in value.items()}
    if isinstance(value, frozenset | set):
        return sorted((plain(v) for v in value), key=repr)
    if isinstance(value, list | tuple):
        return [plain(v) for v in value]
    if isinstance(value, float):
        return repr(value)
    if value is None or isinstance(value, bool | int | str):
        return value
    raise TypeError(f"no plain form for {type(value).__name__}")


def dumps(value: Any) -> str:
    return json.dumps(plain(value), indent=1, ensure_ascii=False) + "\n"
