"""The two places the package starts a git process, with git resolved to a full path."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def _resolved(command: list[str]) -> list[str]:
    """Return ``command`` with its first word resolved on ``PATH``, else as written.

    Only an absolute resolution is used. A relative ``PATH`` entry would resolve
    against the invoking directory, not the subprocess's ``cwd``, so for that case
    the bare name is kept and the lookup happens in the child's context.
    """
    name = command[0]
    return [_absolute_or(shutil.which(name) or name, name), *command[1:]]


def _absolute_or(found: str, name: str) -> str:
    """Return ``found`` when it is an absolute path, else the bare ``name``."""
    return found if os.path.isabs(found) else name


def run_text(
    command: list[str],
    *,
    cwd: Path | None,
    timeout: float,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``command`` and return its output decoded as text.

    The command is a list, never a shell string, and its arguments come from the
    repository and the caller's refs, so no shell parses them.
    """
    return subprocess.run(
        _resolved(command),
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=cwd,
        env=env,
    )


def run_bytes(
    command: list[str],
    *,
    cwd: Path | None,
    timeout: float,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run ``command`` and return its output as exact bytes.

    Bytes keep a path byte-for-byte: text mode would turn a carriage return into
    a line feed.
    """
    return subprocess.run(
        _resolved(command),
        capture_output=True,
        timeout=timeout,
        cwd=cwd,
        env=env,
    )
