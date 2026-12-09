"""Files the app writes for the user: readable by the user only.

A data directory is made with mode 0700 and every file the app creates
outside it (wallet files, PSBTs, label exports) with mode 0600, so other
accounts on the machine cannot read them. A file
that already exists keeps its mode: it is the user's.
"""

from __future__ import annotations

import os
from pathlib import Path

PRIVATE_DIR = 0o700
PRIVATE_FILE = 0o600


def make_private_dir(path: Path) -> None:
    """``mkdir -p``; ``path`` itself gets 0700 when it is created (Python
    gives the missing parents the usual mode, and an existing folder keeps
    its own)."""
    path.mkdir(mode=PRIVATE_DIR, parents=True, exist_ok=True)


def create_private(path: str | Path) -> None:
    """Create ``path`` empty with 0600 if it does not exist, so a writer
    that opens it afterwards (BDK's) never leaves it readable by others."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, PRIVATE_FILE)
    os.close(fd)


def write_private(path: str | Path, text: str, encoding: str = "utf-8") -> None:
    """Write ``text``, creating the file with 0600."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, PRIVATE_FILE)
    with os.fdopen(fd, "w", encoding=encoding) as fh:
        fh.write(text)
