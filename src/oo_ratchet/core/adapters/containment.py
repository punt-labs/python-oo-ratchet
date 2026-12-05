"""Whether what a gate was asked to judge or write lies inside its repository."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import BoundaryError, IncompleteScanError
from oo_ratchet.source_set import Source, SourceSelection

from .gitrepo import GitRepo
from .presence import Presence, PresenceError


class OutsideRepositoryError(BoundaryError):
    """A source or a named file leads out of the repository the gate guards."""


class Containment:
    """Refuse a path that leads out of a gate's repository, links followed.

    A repository nested inside it (another repository, a submodule, a linked
    worktree) is outside too: git reports none of its changes.

    A baseline row is keyed by a repository-relative path and compared through
    git, so a file elsewhere would be recorded under a key no check ever
    judges. Outside a repository the project directory stands in for one.
    """

    _root: Path

    def __new__(cls, root: Path) -> Self:
        self = super().__new__(cls)
        self._root = root
        return self

    @classmethod
    def require(cls, gate: str, src: Source, named: Iterable[str]) -> None:
        """Raise ``OutsideRepositoryError`` naming every path that is outside.

        A path the file system will not answer for (a permission error, a
        link loop) raises ``IncompleteScanError`` naming it.
        """
        bound = cls._around(gate, src)
        if bound is None:
            return
        try:
            found = bound._outside(src, named)
        except PresenceError as exc:
            raise IncompleteScanError(str(exc)) from exc
        if found:
            msg = (
                f"outside the repository at {bound._root}: {', '.join(found)} "
                "(nothing written; a nested repository, submodule or linked "
                "worktree is a repository of its own)"
            )
            raise OutsideRepositoryError(msg)

    @classmethod
    def _around(cls, gate: str, src: Source) -> Self | None:
        """Return the bound a run of ``gate`` on ``src`` is held to.

        ``layers`` keeps its state in the repository holding its source, and
        reports a source in no repository itself: it gets ``None`` then. The
        other gates keep theirs in the working directory's repository.
        """
        if gate != "layers":
            return cls(GitRepo.stateless(Path.cwd()).root or Path.cwd())
        start = SourceSelection(src).start_dir or Path.cwd()
        root = GitRepo.stateless(start).root
        return None if root is None else cls(root)

    def _outside(self, src: Source, named: Iterable[str]) -> list[str]:
        """Return the paths outside: the source's, then each named file.

        The source's portions are judged first; only a source that is inside is
        listed, so that a module linked out of it is found.
        """
        selection = SourceSelection(src)
        found = [str(p) for p in selection.roots if not self._holds(p)]
        if not found:
            found = [str(p) for p in selection.files() if not self._holds(p)]
        return found + [n for n in named if not self._names_inside(n)]

    def _names_inside(self, name: str) -> bool:
        """Return whether a typed file name means a file inside.

        A relative name is read from the repository root or the working
        directory, as the gates look it up. A reading that is on disk wins
        over one that is not; with none on disk, every reading must be inside.
        """
        readings = (self._root / name, Path.cwd() / name)
        present = [p for p in readings if Presence(p).exists()]
        if present:
            return any(map(self._holds, present))
        return all(map(self._holds, readings))

    def _holds(self, path: Path) -> bool:
        """Return whether ``path`` belongs to this repository and no other."""
        Presence(path).exists()  # a link loop or a closed directory stops here
        resolved, root = path.resolve(), self._root.resolve()
        if not resolved.is_relative_to(root):
            return False
        below = (d for d in (resolved, *resolved.parents) if d.is_relative_to(root))
        return not any(self._another(d, root) for d in below if d != root)

    @staticmethod
    def _another(directory: Path, root: Path) -> bool:
        """Return whether git places ``directory`` in a repository other than ``root``.

        Git is asked only where a ``.git`` entry says there may be one.
        """
        if not Presence(directory / ".git").exists():
            return False
        found = GitRepo.stateless(directory).root
        return found is not None and found.resolve() != root
