"""A sandbox repository with a chosen commit history, for the history tests."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox


class HistoryRepo:
    """Commit chosen sets of files, each commit changing every file it names."""

    _sandbox: GitSandbox
    _count: int

    def __new__(cls, sandbox: GitSandbox) -> Self:
        """Drive the history of ``sandbox``."""
        self = super().__new__(cls)
        self._sandbox = sandbox
        self._count = 0
        return self

    @property
    def root(self) -> Path:
        """Return the repository root."""
        return self._sandbox.root

    def change(self, *paths: str, times: int = 1) -> str:
        """Commit a change to all of ``paths``, ``times`` times; return the last."""
        sha = ""
        for _ in range(times):
            self._count += 1
            for path in paths:
                file = self.root / path
                before = file.read_text() if file.exists() else ""
                self._sandbox.write(path, f"{before}N{self._count} = {self._count}\n")
            sha = self._sandbox.commit(f"change {self._count}")
        return sha

    def git(self, *args: str) -> str:
        """Run a git command in the repository."""
        return self._sandbox.run_git(*args)

    def commit(self, message: str) -> None:
        """Commit everything in the work tree."""
        self._sandbox.commit(message)

    def rename(self, old: str, new: str) -> None:
        """Commit the rename of ``old`` to ``new``."""
        self.git("mv", old, new)
        self.commit(f"rename {old}")

    def branch(self, name: str) -> None:
        """Start the branch ``name`` here and go to it."""
        self.git("checkout", "-q", "-b", name)

    def back(self) -> None:
        """Go back to the branch before this one."""
        self.git("checkout", "-q", "-")

    def merge(self, name: str, *options: str) -> None:
        """Merge the branch ``name`` with a merge commit."""
        self.git("merge", "-q", "--no-ff", "-m", f"merge {name}", *options, name)

    def pad(self, times: int = 20) -> None:
        """Add ``times`` commits to an unscanned file: history long enough."""
        self.change("notes.txt", times=times)
