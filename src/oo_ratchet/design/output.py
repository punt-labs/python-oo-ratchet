"""Render advisory design results and diagnose invalid scan requests."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import GitError, IncompleteScanError
from oo_ratchet.source_set import Source, SourceSelection

from .enforcement.output import DesignRun

logger = logging.getLogger(__name__)


class DesignOutput:
    """Validate a parsed request and render its report without gating findings."""

    _root: Source
    _json: bool
    _layers: Path | None
    _base_ref: str | None
    _enforce: bool

    def __new__(cls, args: argparse.Namespace) -> Self:
        """Read the source path and options from the parsed ``args``."""
        self = super().__new__(cls)
        self._root = args.src
        self._json = bool(args.json)
        self._layers = Path(args.layers) if args.layers else None
        self._base_ref = args.base_ref
        self._enforce = bool(args.enforce)
        return self

    def run(self) -> int:
        """Return 2 for invalid input, 1 for an enforced finding, else 0."""
        if not SourceSelection.path(self._root).is_dir():
            logger.warning("Design scan refused: source is not a directory")
            sys.stderr.write(f"oo-ratchet design: {self._root} is not a directory\n")
            return 2
        try:
            design = DesignRun(
                self._root, self._layers, self._base_ref, enforce=self._enforce
            )
            sys.stdout.write(design.render(as_json=self._json))
            return design.status()
        except (GitError, IncompleteScanError, OSError, ValueError) as exc:
            logger.warning("Design scan failed (%s)", type(exc).__name__)
            sys.stderr.write(f"oo-ratchet design: {exc}\n")
            return 2
