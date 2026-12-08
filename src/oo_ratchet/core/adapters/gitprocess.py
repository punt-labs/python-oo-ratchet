"""The places the package starts a process: git, and the plugin commands.

The program is named as the caller wrote it, so the subprocess looks it up on the
``PATH`` of the environment it is given, from its own working directory.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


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
        command,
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
        command,
        capture_output=True,
        timeout=timeout,
        cwd=cwd,
        env=env,
    )


def run_unattended(
    command: list[str], *, timeout: float, env: Mapping[str, str]
) -> subprocess.CompletedProcess[str]:
    """Run ``command`` with no stdin, so it can never wait on a prompt.

    ``oo-ratchet install`` runs ``claude`` and ``ssh`` through it; the command
    is a fixed list, never a shell string.
    """
    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )
