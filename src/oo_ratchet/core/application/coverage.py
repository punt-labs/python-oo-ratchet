"""Whether one scan of a source covers every file a baseline records."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.verdicts import Failure

if TYPE_CHECKING:
    from oo_ratchet.core.domain.scores import Measurement

    from .ports import SourceReader


class Coverage:
    """The recorded files a whole-tree write over this scan would lose.

    A recorded file the scan neither scored nor failed to parse, but which is
    still on disk, lies outside the source the caller named: writing would drop
    its row and stop gating it. A recorded file that failed to parse has no
    score to write, so a reset would drop its row too. A recorded file gone from
    disk is a deletion; its row may go.
    """

    _outside: tuple[str, ...]
    _unparsed: tuple[str, ...]

    def __new__(
        cls, recorded: Iterable[str], measured: Measurement, source: SourceReader
    ) -> Self:
        """Classify each ``recorded`` path against the ``measured`` scan.

        A path neither scored nor recorded as a parse error counts as outside
        the source when ``source`` still has it on disk. Paths that failed to
        parse are tracked separately as unparsed.
        """
        self = super().__new__(cls)
        rows = set(recorded)
        present = measured.paths | measured.parse_errors
        self._outside = tuple(sorted(filter(source.exists, rows - present)))
        self._unparsed = tuple(sorted(rows & measured.parse_errors))
        return self

    def gap(self) -> Failure | None:
        """Return the refusal for recorded files outside the scanned source."""
        if not self._outside:
            return None
        return Failure("partial-source", self._outside)

    def reset_refusal(self) -> Failure | None:
        """Return the refusal a reset owes: a gap, else an unparseable row."""
        gap = self.gap()
        if gap is not None or not self._unparsed:
            return gap
        return Failure("parse-error", self._unparsed)
