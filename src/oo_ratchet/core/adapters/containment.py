"""Whether what a gate was asked to judge or write lies inside its repository."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from itertools import filterfalse
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import BoundaryError, IncompleteScanError
from oo_ratchet.source_set import Source, SourceSelection

from .exactpath import ExactPath
from .gitrepo import GitRepo, work_tree_holding
from .presence import Presence, PresenceError


class OutsideRepositoryError(BoundaryError):
    """A source or a named file leads out of the repository the gate guards."""


def _require_spelled(wrong: list[str]) -> None:
    """Raise for sources inside the repository not spelled as they are on disk.

    A file system that ignores letter case opens one, but its keys would match
    nothing git reports, so nothing in it would be judged.
    """
    if wrong:
        msg = (
            f"spelled differently from the directory on disk: {', '.join(wrong)} "
            "(nothing written); type the path as it is on disk"
        )
        raise BoundaryError(msg)


class Containment:
    """Refuse a path that leads out of a gate's repository, links followed.

    A repository nested inside it (another repository, a submodule, a linked
    worktree) is outside too: git reports none of its changes.

    A baseline row is keyed by a repository-relative path and compared through
    git, so a file elsewhere would be recorded under a key no check ever
    judges. Outside a repository the project directory stands in for one; it
    holds everything below it, checkouts included, since no git judges it.
    """

    _root: Path
    _repository: bool

    def __new__(cls, root: Path, *, repository: bool) -> Self:
        """Bound paths to ``root``; ``repository`` says whether git governs it."""
        self = super().__new__(cls)
        self._root = root
        self._repository = repository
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
            bound._refuse(src, named)
            portions = SourceSelection(src).roots
            _require_spelled([str(p) for p in portions if bound._misspelled(p)])
        except PresenceError as exc:
            raise IncompleteScanError(str(exc)) from exc

    @classmethod
    def _around(cls, gate: str, src: Source) -> Self | None:
        """Return the bound a run of ``gate`` on ``src`` is held to.

        ``layers`` keeps its state in the repository holding its source, and
        reports a source in no repository itself: it gets ``None`` then. The
        other gates keep theirs in the working directory's repository.
        """
        if gate != "layers":
            found = GitRepo.stateless(Path.cwd()).root
            return cls(found or Path.cwd(), repository=found is not None)
        start = SourceSelection(src).start_dir or Path.cwd()
        root = GitRepo.stateless(start).root
        return None if root is None else cls(root, repository=True)

    def _refuse(self, src: Source, named: Iterable[str]) -> None:
        """Raise for the paths outside, saying so when one is a nested one."""
        found = dict(self._outside(src, named))
        if not found:
            return
        judged = tuple(p for paths in found.values() for p in paths)
        notes = ""
        if any(map(self._nested, judged)):
            notes += (
                "; a nested repository, submodule or linked worktree is a "
                "repository of its own"
            )
        if any(map(self._respelled, judged)):
            notes += (
                "; the repository directory is spelled differently there, so "
                "type the path as it is on disk"
            )
        msg = (
            f"outside the repository at {self._root}: {', '.join(found)} "
            f"(nothing written{notes})"
        )
        raise OutsideRepositoryError(msg)

    def _misspelled(self, path: Path) -> bool:
        """Return whether ``path`` is in the repository under names not on disk."""
        resolved, root = path.resolve(), self._root.resolve()
        if not (Presence(resolved).exists() and resolved.is_relative_to(root)):
            return False
        return not ExactPath.present(root, resolved.relative_to(root).as_posix())

    def _respelled(self, path: Path) -> bool:
        """Return whether ``path`` is in the repository under another spelling.

        A file system that ignores letter case opens it, but its key would not
        match git's, so it stays refused.
        """
        resolved, root = path.resolve(), self._root.resolve()
        if resolved.is_relative_to(root) or not Presence(resolved).exists():
            return False
        return any(d.samefile(root) for d in (resolved, *resolved.parents))

    def _outside(
        self, src: Source, named: Iterable[str]
    ) -> Iterator[tuple[str, tuple[Path, ...]]]:
        """Yield each path outside, as typed, with the readings that refused it.

        The source's portions are judged first; only a source that is inside is
        listed, so that a module linked out of it is found.
        """
        selection = SourceSelection(src)
        portions = list(filterfalse(self._holds, selection.roots))
        for path in portions or filterfalse(self._holds, selection.files()):
            yield str(path), (path,)
        for name in named:
            judged, inside = self._name(name)
            if not inside:
                yield name, judged

    def _name(self, name: str) -> tuple[tuple[Path, ...], bool]:
        """Return the readings that decide a typed file name, and its verdict.

        A relative name is read from the repository root or the working
        directory, as the gates look it up. A reading that is on disk wins
        over one that is not; with none on disk, every reading must be inside.
        """
        readings = (self._root / name, Path.cwd() / name)
        present = tuple(p for p in readings if Presence(p).exists())
        if present:
            return present, any(map(self._holds, present))
        return readings, all(map(self._holds, readings))

    def _holds(self, path: Path) -> bool:
        """Return whether ``path`` belongs to this repository and no other."""
        Presence(path).exists()  # a link loop or a closed directory stops here
        below = path.resolve().is_relative_to(self._root.resolve())
        return below and not self._nested(path)

    def _nested(self, path: Path) -> bool:
        """Return whether ``path`` is in a repository inside this one."""
        resolved, root = path.resolve(), self._root.resolve()
        if not (self._repository and resolved.is_relative_to(root)):
            return False
        chain = (resolved, *resolved.parents)
        below = (d for d in chain if d != root and d.is_relative_to(root))
        return any(self._another(d, root) for d in below)

    @staticmethod
    def _another(directory: Path, root: Path) -> bool:
        """Return whether git places ``directory`` in a repository other than ``root``.

        Git is asked only where a ``.git`` entry says there may be one.
        """
        if not Presence(directory / ".git").exists():
            return False
        found = work_tree_holding(directory)
        return found is not None and found.resolve() != root
