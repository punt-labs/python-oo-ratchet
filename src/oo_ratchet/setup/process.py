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

TIMEOUT = 600.0
"""Seconds one ``claude plugin`` command may take: a clone over a slow link."""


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

    def run(self, args: Sequence[str], env: Mapping[str, str]) -> Ran:
        """Run ``args`` with stdin from /dev/null; a start failure is exit 127."""
        try:
            done = run_text(
                list(args), cwd=None, timeout=TIMEOUT, env={**self._environ, **env}
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return Ran(127, "", f"{args[0]}: {exc}")
        return Ran(done.returncode, done.stdout, done.stderr)
