"""Score the source selection as it stood at a commit: ``BaseTree``."""

from __future__ import annotations

import ast
import logging
from collections.abc import Callable
from pathlib import Path
from shutil import rmtree
from typing import Self

from oo_ratchet.core.domain.errors import GitError, IncompleteScanError
from oo_ratchet.core.domain.scores import Measurement, Score
from oo_ratchet.source_history import SourceHistory
from oo_ratchet.source_set import Source, SourceSelection

from .gitrepo import GitRepo
from .scratchtree import GitScratchTree

_PURPOSE = "to score files as they stood there"
_LOG = logging.getLogger(__name__)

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
        with GitScratchTree(self._root).open(ref, _PURPOSE) as checkout:
            top = checkout.root.resolve()
            unscored: list[str] = []
            then = self._selected(history, top, unscored)
            measured = self._with_strays(then, top, renames, unscored)
        if unscored:
            _LOG.warning(
                "no scores from the base commit %s: %s; "
                "files without a base row are judged as new",
                ref,
                unscored[0],
            )

        def current(paths: frozenset[str]) -> frozenset[str]:
            return frozenset(now.get(p, p) for p in paths)

        return Measurement(
            tuple(Score(now.get(s.path, s.path), s.metrics) for s in measured.scores),
            current(measured.parse_errors),
            current(measured.outside),
        )

    def _selected(
        self, history: SourceHistory, top: Path, unscored: list[str]
    ) -> Measurement:
        """Score the selection the commit checked out at ``top`` made itself.

        Settings or a layout that make no valid selection there give no scores,
        and the reason joins ``unscored``. A git failure still stops the run.
        """
        try:
            source = SourceSelection(history.as_committed(self._root.resolve(), top))
        except GitError:
            raise  # a BoundaryError is also a ValueError
        except (ValueError, IncompleteScanError) as exc:
            unscored.append(str(exc))
            return Measurement(())
        if not source.anchor.exists():
            return Measurement(())
        return self._scored(source, top, unscored)

    def _scored(
        self, source: SourceSelection, top: Path, unscored: list[str]
    ) -> Measurement:
        """Score ``source``; an incomplete scan gives no scores and says why."""
        try:
            return self._measure(source, top)
        except IncompleteScanError as exc:
            unscored.append(str(exc))
            return Measurement(())

    def _with_strays(
        self,
        measured: Measurement,
        top: Path,
        renames: dict[str, str],
        unscored: list[str],
    ) -> Measurement:
        """Add the selected files the commit had outside its own selection.

        ``renames`` maps new path to old, and the scores keep the old paths.
        Such a file is scored with its package there, for a row that lacks a
        metric, and is marked ``outside``: it is new to a file with no row.
        """
        found = measured.paths | measured.parse_errors
        root = self._root.resolve()
        files = SourceSelection(self._source).files()
        selected = {p.resolve().relative_to(root).as_posix() for p in files}
        strays = {
            old
            for old in (renames.get(new, new) for new in selected)
            if old not in found and (top / old).is_file()
        }
        scores, errors = list(measured.scores), set(measured.parse_errors)
        for home in sorted({self._home(top, old) for old in strays}):
            there = self._scored(SourceSelection(home), top, unscored)
            scores += [s for s in there.scores if s.path in strays - found]
            errors |= there.parse_errors & strays
            found |= there.paths
        return Measurement(tuple(scores), frozenset(errors), frozenset(strays))

    def _measure(self, source: SourceSelection, top: Path) -> Measurement:
        """Score ``source``, a file that cannot be scored standing as unparseable.

        Only the files whose rows are being completed matter, so another file's
        problem at the base does not stop the scan.
        """
        for path in source.files():
            try:
                self._probe(path)
            except (IncompleteScanError, RecursionError):
                if not path.parent.resolve().is_relative_to(top):
                    raise
                self._blank(path)
        return self._score(source, top)

    @staticmethod
    def _probe(path: Path) -> None:
        """Raise if a scorer could not get through the module at ``path``.

        A syntax error passes: the scorer reports that itself.
        """
        text = SourceSelection.read_source(path)
        try:
            ast.parse(text)
        except (SyntaxError, ValueError):
            return

    @staticmethod
    def _blank(path: Path) -> None:
        """Put an unparseable file at ``path``, whatever stood there."""
        if path.is_dir() and not path.is_symlink():
            rmtree(path)
        else:
            path.unlink()  # a link is replaced, never written through
        path.write_text("(\n", encoding="utf-8")

    @staticmethod
    def _home(top: Path, old: str) -> Path:
        """Return what to scan for ``old``: its outermost package, else itself."""
        home = (top / old).parent
        if home == top:
            return top / old
        while home.parent != top and (home.parent / "__init__.py").is_file():
            home = home.parent
        return home
