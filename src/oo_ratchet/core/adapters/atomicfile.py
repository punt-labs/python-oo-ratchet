"""Replace a state file whole or not at all."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


class AtomicFile:
    """Write a file's new text beside it, then rename it over the old one.

    The text goes to a temporary file in the same directory, which is flushed
    and synced to disk before a rename (``os.replace``) moves it over the
    target. A write, sync or rename that fails leaves the previous file
    byte-identical and removes the temporary file, so a baseline is never left
    half-written.
    """

    @staticmethod
    def write(path: Path, text: str) -> None:
        """Replace ``path`` with ``text``, creating its directory if needed."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            Path(name).replace(path)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
