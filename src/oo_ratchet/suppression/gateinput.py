"""Read a target's files and pyproject, and build its suppression report."""

from __future__ import annotations

import tokenize
from pathlib import Path
from typing import Self

from oo_ratchet.source_set import Source, SourceSelection

from .census import SuppressionCensus
from .pyproject import PerFileIgnoresCounter
from .report import SuppressionReport


class Scanner:
    """Discover Python files under a target and build a suppression report."""

    _report: SuppressionReport

    def __new__(cls, target: Source, project_root: Path | None = None) -> Self:
        self = super().__new__(cls)
        root = project_root if project_root is not None else Path.cwd()
        file_results = SuppressionCensus(self._read_all(target)).files
        pfi = PerFileIgnoresCounter(root / "pyproject.toml")
        report = SuppressionReport.from_files(file_results, pfi.total, pfi.breakdown)
        # A namespace report keys files relative to the project root.
        self._report = SourceSelection(target).select(
            lambda _: report,
            lambda _: SuppressionReport.rebased(report, str(root.resolve()) + "/", ""),
        )
        return self

    @property
    def report(self) -> SuppressionReport:
        """Return the aggregated suppression report."""
        return self._report

    @staticmethod
    def _read(path: Path) -> str:
        """Decode ``path`` honoring its PEP 263 coding cookie.

        Without a usable cookie, or when the read fails, it is read again as
        strict UTF-8 through ``SourceSelection.text``: a module that cannot be
        read or decoded raises ``IncompleteScanError`` and the run exits 2.
        """
        try:
            with tokenize.open(path) as f:
                return f.read()
        except (SyntaxError, OSError, UnicodeDecodeError):
            return SourceSelection.text(path)

    @staticmethod
    def _read_all(target: Source) -> dict[str, str]:
        return {str(p): Scanner._read(p) for p in SourceSelection(target).files()}
