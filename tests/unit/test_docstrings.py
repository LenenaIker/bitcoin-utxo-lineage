"""Every public class and function of ``thegreycow.core`` has its own
docstring, so the reference of the public manual (mkdocstrings) has a
summary for each. A dataclass without one gets ``Name(field, ...)`` from
Python, which does not count."""

from __future__ import annotations

import inspect

from thegreycow import core


def _documented(obj: object) -> bool:
    doc = obj.__doc__
    if not doc or not doc.strip():
        return False
    name = getattr(obj, "__name__", "")
    return not (inspect.isclass(obj) and doc.startswith(f"{name}("))


def test_every_public_class_and_function_has_a_docstring() -> None:
    missing = [
        name
        for name in core.__all__
        if (inspect.isclass(obj := getattr(core, name)) or inspect.isfunction(obj))
        and not _documented(obj)
    ]
    assert missing == []


def test_the_public_names_are_unique() -> None:
    assert len(core.__all__) == len(set(core.__all__))
