"""Score the source selection as it stood at a commit: ``BaseTree``."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.scores import Measurement, Score
from oo_ratchet.source_history import SourceHistory
from oo_ratchet.source_set import Source, SourceSelection

from .gitrepo import GitRepo
from .scratchtree import GitScratchTree

type TreeScorer = Callable[[Source, Path], Measurement]
"""Score the source selection of the tree rooted at the given path."""


class BaseScores:
    """Scan a scratch checkout of a commit with the gate's own scorer.

    Both sides of a comparison are then measured by the same code. A commit is
    scanned once.
    """

    _root: Path
    _source: Source
    _score: TreeScorer
    _scanned: dict[str, Measurement]

    def __new__(cls, root: Path, source: Source, score: TreeScorer) -> Self:
        """Score ``source``, a selection inside the repository at ``root``."""
        self = super().__new__(cls)
        self._root = root
        self._source = source
        self._score = score
        self._scanned = {}
        return self

    def scores_at(self, ref: str) -> Measurement:
        """Return the scores at ``ref``, a renamed file under its current path."""
        if ref not in self._scanned:
            self._scanned[ref] = self._scan(ref)
        return self._scanned[ref]

    def _scan(self, ref: str) -> Measurement:
        renames = GitRepo.stateless(self._root).changes_since(ref).renames
        now = {old: new for new, old in renames.items()}
        history = SourceHistory(SourceSelection(self._source).target)
        with GitScratchTree(self._root).open(ref) as checkout:
            top = checkout.root.resolve()
            then = SourceSelection(history.at_base(self._root.resolve(), top, renames))
            if not then.anchor.exists():
                return Measurement(())
            measured = self._score(then, top)
        return Measurement(
            tuple(Score(now.get(s.path, s.path), s.metrics) for s in measured.scores),
            frozenset(now.get(p, p) for p in measured.parse_errors),
        )
