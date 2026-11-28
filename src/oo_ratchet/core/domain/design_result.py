"""What one design scan found: the findings, the unreadable files, the size."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .findings import Rules

if TYPE_CHECKING:
    from pathlib import Path

    from .findings import Finding


@dataclass(frozen=True, slots=True)
class DesignResult:
    """Findings in report order, the unparseable files and the files scanned."""

    findings: tuple[Finding, ...]
    skipped: tuple[Path, ...]
    files: int

    def counts(self) -> dict[str, int]:
        """Return the number of findings per rule, every rule listed."""
        tally = Counter(f.rule for f in self.findings)
        return {rule: tally[rule] for rule in Rules.ordered()}
