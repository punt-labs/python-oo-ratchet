"""Give a recorded row the metrics it was written without, from the base tree."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Self

from oo_ratchet.core.domain.errors import IncompleteScanError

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
    ) -> dict[str, float] | None:
        """Return ``recorded`` with each metric of ``current`` it lacks filled in.

        ``path`` is the file's current path. A file the base tree does not have
        keeps its row, and the gap is judged by the metric's target.

        Raises:
            IncompleteScanError: the file at the base cannot be parsed.
        """
        if recorded is None:
            return None
        lacking = current.keys() - recorded.keys()
        if not lacking or self._ref is None:
            # Nothing to score, or no base to score it from.
            return dict(recorded)
        measured = self._tree.scores_at(self._ref)
        if path in measured.parse_errors:
            msg = f"{path} could not be parsed at the base {self._ref}"
            raise IncompleteScanError(msg)
        scored = measured.metrics().get(path, {})
        return {**{m: scored[m] for m in lacking if m in scored}, **recorded}
