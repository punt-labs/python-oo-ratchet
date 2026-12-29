"""The real ``Shell``: programs on PATH, run with no stdin."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.gitprocess import run_bytes

from .plugin import Ran

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

_TIMED_OUT = 124
"""The exit code of a program stopped at its timeout, as timeout(1) reports it."""
_NOT_STARTED = 127
"""The exit code of a program that could not start, as a shell reports it."""


class SystemShell:
    """Find and run programs as one environment does."""

    _environ: Mapping[str, str]
    _cwd: Path | None

    def __new__(
        cls, environ: Mapping[str, str] = os.environ, cwd: Path | None = None
    ) -> Self:
        """Find programs on ``environ``'s PATH and run them with ``environ``.

        ``cwd`` is where they run; ``None`` is this process's directory.
        """
        self = super().__new__(cls)
        self._environ = environ
        self._cwd = cwd
        return self

    def found(self, name: str) -> bool:
        """Return whether ``name`` is on the environment's PATH."""
        return shutil.which(name, path=self._environ.get("PATH")) is not None

    def setting(self, name: str) -> str | None:
        """Return the environment variable ``name``."""
        return self._environ.get(name)

    def run(self, args: Sequence[str], timeout: float) -> Ran:
        """Run ``args`` with stdin from /dev/null; a timeout is exit 124, not raised.

        Output is UTF-8 with each undecodable byte replaced by U+FFFD, so a
        program that prints garbage gives text a caller reports, never a raise.
        """
        try:
            done = run_bytes(
                list(args), cwd=self._cwd, timeout=timeout, env=dict(self._environ)
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return _unfinished(args[0], exc)
        return Ran(done.returncode, _decoded(done.stdout), _decoded(done.stderr))


def _decoded(raw: bytes) -> str:
    """Return ``raw`` as UTF-8 text, line ends as text mode gives them."""
    text = raw.decode("utf-8", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _unfinished(program: str, exc: OSError | subprocess.TimeoutExpired) -> Ran:
    """Return the run of a program that timed out (124) or never started (127)."""
    if isinstance(exc, subprocess.TimeoutExpired):
        return Ran(_TIMED_OUT, "", f"{program}: timed out after {exc.timeout:g} s")
    return Ran(_NOT_STARTED, "", f"{program}: {exc}")
