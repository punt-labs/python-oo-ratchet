"""The real ``Shell``: programs on PATH, run with no stdin."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

from oo_ratchet.core.adapters.gitprocess import run_unattended

from .plugin import Ran

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

TIMEOUT = 600.0
"""Seconds one ``claude plugin`` command may take: a clone over a slow link."""


class SystemShell:
    """Find and run programs as this process's environment does."""

    def found(self, name: str) -> bool:
        """Return whether ``name`` is on PATH."""
        return shutil.which(name) is not None

    def setting(self, name: str) -> str | None:
        """Return the environment variable ``name``."""
        return os.environ.get(name)

    def run(self, args: Sequence[str], env: Mapping[str, str]) -> Ran:
        """Run ``args`` with stdin from /dev/null; a start failure is exit 127."""
        try:
            done = run_unattended(
                list(args), timeout=TIMEOUT, env={**os.environ, **env}
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return Ran(127, "", f"{args[0]}: {exc}")
        return Ran(done.returncode, done.stdout, done.stderr)
