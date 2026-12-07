"""The full path of a program a test starts, found as subprocess finds it."""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from pathlib import Path


def program(name: str, env: Mapping[str, str] | None = None) -> str:
    """Return ``name`` resolved on the ``PATH`` a subprocess would search.

    A subprocess given ``env`` looks a bare name up on that environment's
    ``PATH`` (``os.defpath`` when it has none); without ``env``, on this
    process's. Resolving it the same way starts the same program. A match under
    a relative ``PATH`` entry is returned absolute, so it still names the same
    file when the caller runs it from another working directory.

    Raises:
        FileNotFoundError: no such program on that ``PATH``, as subprocess raises.
    """
    path = None if env is None else env.get("PATH", os.defpath)
    found = shutil.which(name, path=path)
    if found is None:
        msg = f"{name} is not on PATH"
        raise FileNotFoundError(msg)
    return str(Path(found).absolute())
