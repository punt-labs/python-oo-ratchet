"""What ``goal summary`` needs of git: scratch checkouts."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from pathlib import Path


class Scratch(Protocol):
    """A throwaway checkout of one commit, for ``goal summary``."""

    @property
    def root(self) -> Path:
        """Return the top of the checkout."""
        ...


class ScratchTree(Protocol):
    """Opens a detached checkout of a commit and removes it afterwards."""

    def open(self, ref: str) -> AbstractContextManager[Scratch]:
        """Return the checkout of ``ref``; raises GitError when it fails."""
        ...
