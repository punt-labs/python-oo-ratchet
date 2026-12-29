"""Render design results and diagnose invalid scan requests."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.errors import GitError, IncompleteScanError
from oo_ratchet.source_set import Source, SourceSelection
from oo_ratchet.sources import Sources

from .enforcement.output import DesignRun

if TYPE_CHECKING:
    from oo_ratchet.cli_run import Output

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DesignOutput:
    """One design request: validate it, render its report, and return its exit code.

    ``base_ref`` compares with the merge base of REF and HEAD; ``enforce``
    makes an added finding of a gate-capable rule exit 1.
    """

    root: Source
    layers: Path | None
    base_ref: str | None
    enforce: bool

    def run(self, output: Output) -> int:
        """Return 2 for invalid input, 1 for an enforced finding, else 0."""
        if not Sources.directory(SourceSelection.path(self.root)):
            logger.warning("Design scan refused: source is not a directory")
            return output.refused(f"{self.root} is not a directory")
        try:
            design = DesignRun(
                self.root, self.layers, self.base_ref, enforce=self.enforce
            )
            sys.stdout.write(design.render(as_json=output.json))
            return design.status()
        except (GitError, IncompleteScanError, OSError, ValueError) as exc:
            logger.warning("Design scan failed (%s)", type(exc).__name__)
            return output.refused(str(exc))
