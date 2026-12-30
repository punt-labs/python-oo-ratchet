"""The places the package starts a process: git, and the plugin commands.

The program is named as the caller wrote it, so the subprocess looks it up on the
``PATH`` of the environment it is given, from its own working directory.
"""

from __future__ import annotations

import subprocess
from contextlib import suppress
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_LAST_WRITES = 10
"""Seconds a stopped command's own children get to end."""


def _finish[Out: (str, bytes)](
    process: subprocess.Popen[Out], timeout: float
) -> subprocess.CompletedProcess[Out]:
    """Wait for ``process``; cut short, end it and what it started.

    Killing git leaves the git it started (``worktree add`` starts one to write
    the files) running, and that one still writes where the caller is about to
    clean up. It holds the output open, so the end of the output is its end.
    That can take ``_LAST_WRITES`` beyond ``timeout``. What cut the command short
    is what is raised, also when the output so far is not text. A second stop
    during the wait ends it and is raised instead.
    """
    with process:
        try:
            out, err = process.communicate(timeout=timeout)
        except BaseException:
            process.kill()
            with suppress(Exception):
                process.communicate(timeout=_LAST_WRITES)
            raise
    return subprocess.CompletedProcess(process.args, process.returncode, out, err)


def run_text(
    command: list[str],
    *,
    cwd: Path | None,
    timeout: float,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``command`` and return its output decoded as text.

    The command is a list, never a shell string, and its arguments come from the
    repository and the caller's refs, so no shell parses them. Its stdin is
    /dev/null, so it never reads the caller's input. That does not stop a prompt:
    git and ssh open /dev/tty for a password, so a caller that must not wait sets
    ``GIT_TERMINAL_PROMPT=0`` or ``BatchMode=yes`` itself.
    """
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=cwd,
        env=env,
    )
    return _finish(process, timeout)


def run_bytes(
    command: list[str],
    *,
    cwd: Path | None,
    timeout: float,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run ``command`` and return its output as exact bytes.

    Bytes keep a path byte-for-byte: text mode would turn a carriage return into
    a line feed. Its stdin is /dev/null, as ``run_text``'s is.
    """
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=env,
    )
    return _finish(process, timeout)
