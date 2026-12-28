"""Give a recorded row the metrics it was written without, from the base tree."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Self

from oo_ratchet.core.domain.errors import GitError, IncompleteScanError
from oo_ratchet.core.domain.scores import CompletedRow

from .ports import BaseTree

Row = Mapping[str, float]


class RowCompletion:
    """Complete baseline rows that an older version wrote.

    A metric the row lacks takes the score of the file as it stood at the base,
    so an upgrade that adds a metric moves nothing by itself. The base tree is
    scored only when a row lacks a metric.
    """

    _tree: BaseTree
    _ref: str | None

    def __new__(cls, tree: BaseTree, ref: str | None) -> Self:
        """Complete rows from ``tree`` at ``ref``; no ref leaves them as they are."""
        self = super().__new__(cls)
        self._tree = tree
        self._ref = ref
        return self

    def complete(
        self, path: str, recorded: Row | None, current: Row
    ) -> CompletedRow | None:
        """Return ``recorded`` with each metric of ``current`` it lacks filled in.

        ``path`` is the file's current path. A file the base tree does not have
        keeps its row, and the result names the metrics that tree cannot give.

        Raises:
            IncompleteScanError: the file at the base cannot be parsed.
        """
        if recorded is None:
            return None
        lacking = self._lacking(recorded, current)
        if not lacking or self._ref is None:
            # Nothing to score, or no base to score it from.
            return CompletedRow(dict(recorded))
        measured = self._tree.scores_at(self._ref)
        if path in measured.parse_errors:
            msg = f"{path} could not be read or parsed at the base commit {self._ref}"
            raise IncompleteScanError(msg)
        scored = measured.metrics().get(path, {})
        filled = {**{m: scored[m] for m in lacking if m in scored}, **recorded}
        absent = frozenset[str]() if path in measured.paths else lacking
        return CompletedRow(filled, absent)

    def unrecorded(self, path: str) -> CompletedRow | None:
        """Return the base tree's scores of ``path``, a file it has with no row.

        ``None`` when it was not in the source selection there, or its content
        there does not decode or parse: it has no scores, so nothing can be
        worse than it. Also ``None`` with no base.

        Raises:
            GitError: git cannot read the base.
            IncompleteScanError: the base was scanned without the file.
        """
        if self._ref is None:
            return None
        try:
            measured = self._tree.scores_at(self._ref)
        except GitError as exc:
            msg = f"cannot read {path} at the base commit {self._ref}: {exc}"
            raise GitError(msg) from exc
        if path in measured.outside | measured.parse_errors:
            return None
        scored = measured.metrics().get(path)
        if scored is None:
            msg = f"{path} could not be scored at the base commit {self._ref}"
            raise IncompleteScanError(msg)
        return CompletedRow(scored)

    def stranded(self, recorded: Row | None, current: Row) -> str:
        """Return why ``recorded`` cannot be judged with no base, "" when it can."""
        if recorded is None or self._ref is not None:
            return ""
        lacking = self._lacking(recorded, current)
        if not lacking:
            return ""
        return (
            f"its baseline row lacks {', '.join(sorted(lacking))} and no base "
            "commit resolves to compare with; fetch origin/main, or reset the "
            "baseline with rebaseline --reason TEXT, without --file"
        )

    @staticmethod
    def _lacking(recorded: Row, current: Row) -> frozenset[str]:
        return frozenset(current.keys() - recorded.keys())
