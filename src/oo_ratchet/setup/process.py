"""The real ``Shell``: programs on PATH, run with no stdin."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.gitprocess import run_text

from .plugin import Ran

if TYPE_CHECKING:
    from collections.abc import Sequence

_TIMED_OUT = 124
"""The exit code of a program stopped at its timeout, as timeout(1) reports it."""
_NOT_STARTED = 127
"""The exit code of a program that could not start, as a shell reports it."""


class SystemShell:
    """Find and run programs as one environment does."""

    _environ: Mapping[str, str]

    def __new__(cls, environ: Mapping[str, str] = os.environ) -> Self:
        """Find programs on ``environ``'s PATH and run them with ``environ``."""
        self = super().__new__(cls)
        self._environ = environ
        return self

    def found(self, name: str) -> bool:
        """Return whether ``name`` is on the environment's PATH."""
        return shutil.which(name, path=self._environ.get("PATH")) is not None

    def setting(self, name: str) -> str | None:
        """Return the environment variable ``name``."""
        return self._environ.get(name)

    def run(self, args: Sequence[str], env: Mapping[str, str], timeout: float) -> Ran:
        """Run ``args`` with stdin from /dev/null; a timeout is exit 124, not raised."""
        try:
            done = run_text(
                list(args), cwd=None, timeout=timeout, env={**self._environ, **env}
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return _unfinished(args[0], exc)
        return Ran(done.returncode, done.stdout, done.stderr)


def _unfinished(program: str, exc: OSError | subprocess.TimeoutExpired) -> Ran:
    """Return the run of a program that timed out (124) or never started (127)."""
    if isinstance(exc, subprocess.TimeoutExpired):
        return Ran(_TIMED_OUT, "", f"{program}: timed out after {exc.timeout:g} s")
    return Ran(_NOT_STARTED, "", f"{program}: {exc}")
