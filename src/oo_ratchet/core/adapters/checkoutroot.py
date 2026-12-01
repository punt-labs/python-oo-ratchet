"""Where the search for a project's own ``pyproject.toml`` stops."""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

from oo_ratchet.core.domain.errors import BoundaryError

_TIMEOUT_S = 30


class CheckoutRoot:
    """Decide whether a directory is the root of a checkout with its own policy.

    A ``.git`` directory is a root. A ``.git`` file is a root unless git
    identifies the checkout as a submodule, which belongs to the project above
    it: a linked worktree and a ``--separate-git-dir`` repository are roots.
    A ``.git`` entry that cannot be classified raises ``BoundaryError`` naming
    it, so no search ever reads a policy past a checkout it cannot place.
    """

    @staticmethod
    def ends_search(directory: Path) -> bool:
        """Return whether a search upward from below ``directory`` stops there."""
        marker = directory / ".git"
        mode = CheckoutRoot._mode(marker)
        if mode is None:
            return False
        if stat.S_ISDIR(mode):
            return True
        if not stat.S_ISREG(mode):
            raise BoundaryError(f"{marker} is neither a directory nor a gitdir file")
        CheckoutRoot._require_directory(marker, CheckoutRoot._named_gitdir(marker))
        return not CheckoutRoot._submodule(marker)

    @staticmethod
    def _mode(marker: Path) -> int | None:
        """Return the file type ``marker`` resolves to; ``None`` when it is absent."""
        if not CheckoutRoot._present(marker):
            return None
        try:
            return marker.stat().st_mode
        except OSError as exc:
            raise BoundaryError(f"{marker} cannot be resolved: {exc}") from exc

    @staticmethod
    def _present(marker: Path) -> bool:
        """Return whether ``marker`` exists as an entry, even a dangling link."""
        try:
            marker.lstat()
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise BoundaryError(f"{marker} cannot be inspected: {exc}") from exc
        return True

    @staticmethod
    def _named_gitdir(marker: Path) -> Path:
        """Return the gitdir a ``gitdir: PATH`` file names, relative to its checkout."""
        try:
            text = marker.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise BoundaryError(f"{marker} cannot be read: {exc}") from exc
        prefix, _, value = text.partition(":")
        if prefix != "gitdir" or not value.strip():
            raise BoundaryError(f"{marker} names no gitdir")
        return marker.parent / value.strip()  # an absolute value replaces the parent

    @staticmethod
    def _require_directory(marker: Path, gitdir: Path) -> None:
        """Raise unless ``gitdir`` is a directory this process can read."""
        try:
            mode = gitdir.stat().st_mode
        except OSError as exc:
            raise BoundaryError(f"{marker} names gitdir {gitdir}: {exc}") from exc
        if not stat.S_ISDIR(mode) or not os.access(gitdir, os.R_OK | os.X_OK):
            msg = f"{marker} names gitdir {gitdir}, not a readable directory"
            raise BoundaryError(msg)

    @staticmethod
    def _submodule(marker: Path) -> bool:
        """Return whether git places the checkout of ``marker`` in a superproject."""
        args = ["git", "-C", str(marker.parent)]
        args += ["rev-parse", "--show-superproject-working-tree"]
        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=_TIMEOUT_S,
                check=False,
                env=CheckoutRoot._environment(),
            )
        except (OSError, subprocess.TimeoutExpired, UnicodeError) as exc:
            raise BoundaryError(f"{marker}: git cannot classify it: {exc}") from exc
        if result.returncode != 0:
            detail = result.stderr.strip()
            raise BoundaryError(f"{marker}: git cannot classify it: {detail}")
        return bool(result.stdout.strip())

    @staticmethod
    def _environment() -> dict[str, str]:
        """Return the caller's environment in the C locale, without GIT_* overrides."""
        kept = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return {**kept, "LC_ALL": "C"}
