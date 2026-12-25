"""Which recorded rows a whole-source write keeps as they are."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from oo_ratchet.core.domain.scores import Measurement, Rows

    from .ports import SourceReader


class Coverage:
    """The recorded rows a whole-source write over this scan leaves as they are.

    A recorded file outside the source the caller named keeps its row, on disk
    or not: one baseline can hold several packages, each written by its own
    run, and the row of a file renamed in another package stays for that
    package's run to carry. A recorded file inside the source that the scan
    did not score keeps its row while it is on disk; gone from disk it is a
    deletion, and its row may go. A row keyed outside the repository (an
    absolute path, or one through ``..``) is never kept. The scan is complete
    (``Measurement.complete``): every file of the source parsed.
    """

    _outside: tuple[str, ...]

    def __new__(
        cls, recorded: Iterable[str], measured: Measurement, source: SourceReader
    ) -> Self:
        """Find the ``recorded`` paths a write over the ``measured`` scan keeps.

        ``source`` says whether a path lies outside the scanned source or is
        still on disk.
        """
        self = super().__new__(cls)
        unscored = sorted(set(recorded) - measured.paths)
        self._outside = tuple(p for p in unscored if cls._keeps(source, p))
        return self

    @staticmethod
    def _keeps(source: SourceReader, path: str) -> bool:
        """Return whether the unscored row of ``path`` stays."""
        key = PurePosixPath(path)
        if key.is_absolute() or ".." in key.parts:
            return False
        return source.retains(path)

    def kept(self) -> tuple[str, ...]:
        """Return the recorded files whose rows the write keeps, sorted."""
        return self._outside

    def with_kept(self, stored: Rows, current: Rows) -> Rows:
        """Return ``current`` plus the ``stored`` rows the write keeps."""
        return {**{path: stored[path] for path in self._outside}, **current}
