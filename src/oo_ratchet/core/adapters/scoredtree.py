"""A work tree already scored once: the ``SourceReader`` of a gate run."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.scores import Measurement
from oo_ratchet.source_set import SourceSelection

from .basescores import BaseScores
from .exactpath import ExactPath
from .scanroots import ScanRoots

if TYPE_CHECKING:
    from oo_ratchet.source_set import Source

    from .basescores import TreeScorer


class ScoredTree:
    """Answer a gate's questions about a tree scored before the gate started.

    The gate's CLI scores the tree once, to render views and to validate its
    input; this adapter hands that measurement to the operations instead of
    scanning again. ``key`` names a scored file by any spelling a person
    typed: repo-relative, absolute, or relative to the working directory.
    """

    _root: Path
    _measurement: Measurement
    _scope: ScanRoots
    _base: BaseScores

    def __new__(
        cls, root: Path, measurement: Measurement, source: Source, score: TreeScorer
    ) -> Self:
        """Hold the tree at ``root`` and the ``measurement`` of its ``source``.

        ``score`` scores the source as it stood at a commit.
        """
        self = super().__new__(cls)
        self._root = root
        self._measurement = measurement
        self._scope = ScanRoots(root, SourceSelection(source).roots)
        self._base = BaseScores(root, source, score)
        return self

    def measure(self) -> Measurement:
        """Return the scan the gate started with."""
        return self._measurement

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

    def nested(self) -> tuple[str, ...]:
        """Return the scanned roots that are part of a package of this repository.

        A repository checked out inside another's package is whole.
        """
        return self._scope.nested()

    def key(self, requested: str) -> str:
        """Return the scored key ``requested`` names, else ``requested`` itself.

        A relative spelling is tried against the repository root first, then
        the working directory.
        """
        scored = self._measurement.paths
        if requested in scored:
            return requested
        index = {(self._root / key).resolve(): key for key in scored}
        path = Path(requested)
        if not path.is_absolute():
            hit = index.get((self._root / path).resolve())
            if hit is not None:
                return hit
        return index.get(path.resolve(), requested)
