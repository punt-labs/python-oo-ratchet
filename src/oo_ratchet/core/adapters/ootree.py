"""The OO gate's work tree: a ``SourceReader`` over one scoring run."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.scores import Measurement, Score
from oo_ratchet.source_set import SourceSelection

from .basescores import BaseScores
from .exactpath import ExactPath
from .scanroots import ScanRoots

if TYPE_CHECKING:
    from oo_ratchet.oo.tree import Scorer
    from oo_ratchet.source_set import Source


class OoTree:
    """Answer the operations' questions about the scored tree.

    The work tree is scored once, by the ``Scorer`` the gate built; every path
    is repo-relative POSIX.
    """

    _root: Path
    _measured: Measurement
    _scope: ScanRoots
    _base: BaseScores

    def __new__(
        cls,
        root: Path,
        scorer: Scorer,
        names: Sequence[str],
        source: Source,
        score: Callable[[Source, Path], Scorer],
    ) -> Self:
        """Take the scores of ``scorer`` for the metrics in ``names``.

        ``root`` is where ``exists`` and the path lookups resolve a path.
        ``source`` is what was scanned, and ``score`` builds the scorer that
        reads it as it stood at a commit.
        """
        self = super().__new__(cls)
        self._root = root
        self._scope = ScanRoots(root, SourceSelection(source).roots)
        self._measured = cls.scored(scorer, names)
        self._base = BaseScores(
            root, source, lambda then, top: cls.scored(score(then, top), names)
        )
        return self

    @staticmethod
    def scored(scorer: Scorer, names: Sequence[str]) -> Measurement:
        """Return what ``scorer`` found; an unparseable file has no score."""
        return Measurement(
            tuple(
                Score(str(r["file"]), {k: float(r[k]) for k in names if k in r})
                for r in scorer.results
                if "error" not in r
            ),
            scorer.parse_errors,
        )

    def measure(self) -> Measurement:
        """Return the scores and the unparseable files."""
        return self._measured

    def scores_at(self, ref: str) -> Measurement:
        """Return the scores of the source as it stood at ``ref``."""
        return self._base.scores_at(ref)

    def exists(self, path: str) -> bool:
        """Return whether the repo-relative ``path`` is on disk, by exact name.

        A path the file system will not answer for raises ``PresenceError``
        (see ``ExactPath``); it is never read as deleted.
        """
        return ExactPath.present(self._root, path)

    def retains(self, path: str) -> bool:
        """Return whether a whole-source write leaves the row of ``path`` alone.

        It does when the repo-relative ``path`` lies outside the scanned
        source (the roots the gate was given; with none, the repository), or
        is still on disk. A second spelling of a scored file (``./pkg/a.py``)
        is not left: the file has its row.
        """
        if self.key(path) != path:
            return False
        return not self._scope.covers(path) or self.exists(path)

    def key(self, requested: str) -> str:
        """Return the scored-file key any spelling of a path names.

        A scored key, an absolute path, a ``./`` prefix or a redundant segment
        all name the same file; a path relative to the working directory is the
        last resort. A path that names no scored file is returned unchanged.
        """
        keys = self._measured.paths
        if requested in keys:
            return requested
        index = {(self._root / key).resolve(): key for key in keys}
        path = Path(requested)
        if not path.is_absolute():
            hit = index.get((self._root / path).resolve())
            if hit is not None:
                return hit
        return index.get(path.resolve(), requested)
