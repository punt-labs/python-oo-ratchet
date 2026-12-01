"""Where the search for a project's own ``pyproject.toml`` stops."""

from __future__ import annotations

from pathlib import Path


class CheckoutRoot:
    """Decide whether a directory is the root of a checkout with its own policy.

    An independent repository (a ``.git`` directory) and a linked worktree of
    one (a ``.git`` file naming a gitdir that holds ``commondir``) are roots:
    a project's policy is never read from a directory above them. A submodule
    (any other ``.git`` file) is not a root: it belongs to the project above it.
    """

    @staticmethod
    def ends_search(directory: Path) -> bool:
        """Return whether a search upward from below ``directory`` stops there."""
        marker = directory / ".git"
        if marker.is_dir():
            return True
        return marker.is_file() and CheckoutRoot._linked_worktree(marker)

    @staticmethod
    def _linked_worktree(marker: Path) -> bool:
        """Return whether the ``.git`` file names a linked worktree's gitdir."""
        try:
            text = marker.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return True  # an unreadable marker is a boundary: never read above it
        prefix = "gitdir:"
        if not text.startswith(prefix):
            return True
        gitdir = Path(text[len(prefix) :].strip())
        if not gitdir.is_absolute():
            gitdir = marker.parent / gitdir
        return (gitdir / "commondir").is_file()
