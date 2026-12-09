"""Every cache has one owner.

A memo is filled only by the object that owns it, through ``self``: another
module that reaches into it ties the two together and makes the cache's
validity depend on code far from it.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import thegreycow

SRC = Path(thegreycow.__file__).parent
MEMO = re.compile(r"(^|_)memo(_|s?$)", re.IGNORECASE)
"""``memo`` as a word of the name: ``pair_memo``, ``_memo``, not
``new_in_memory``."""


def foreign_memo_uses(tree: ast.AST) -> list[tuple[int, str]]:
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute) or not MEMO.search(node.attr):
            continue
        owner = node.value
        if isinstance(owner, ast.Name) and owner.id in ("self", "cls"):
            continue
        found.append((node.lineno, ast.unparse(node)))
    return found


def test_no_module_touches_another_objects_memo() -> None:
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for line, text in foreign_memo_uses(tree):
            offenders.append(f"{path.relative_to(SRC)}:{line}: {text}")
    assert not offenders, "\n".join(offenders)


def test_the_check_sees_a_foreign_memo() -> None:
    code = "engine.linked_memo[k] = 1\nself._memo[k] = 2\nbdk.new_in_memory()\n"
    assert foreign_memo_uses(ast.parse(code)) == [(1, "engine.linked_memo")]
