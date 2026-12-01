"""Read a target's files and pyproject, and build its suppression report."""

from __future__ import annotations

import tokenize
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import IncompleteScanError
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

        Without a usable cookie, or when the file cannot be opened, it is read
        again as strict UTF-8 through ``SourceSelection.text``. A decode failure
        under a valid declared encoding means the source contradicts its own
        cookie, so it raises ``IncompleteScanError`` and the run exits 2.
        """
        try:
            with tokenize.open(path) as f:
                return f.read()
        except (SyntaxError, OSError):
            return SourceSelection.text(path)
        except UnicodeDecodeError as exc:
            raise IncompleteScanError(
                f"cannot read {path}: not valid under its declared encoding "
                f"({exc.reason})"
            ) from exc

    @staticmethod
    def _read_all(target: Source) -> dict[str, str]:
        return {str(p): Scanner._read(p) for p in SourceSelection(target).files()}
