"""Run the design scan the way the entry does: a source selection, then a report."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.design.enforcement.output import _DesignReport
from oo_ratchet.design.scan import DesignScanner
from oo_ratchet.source_set import SourceSelection

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.source_set import Source


def design_json(root: Source, layers: Path | None = None) -> str:
    """Return the design scan of ``root`` as the ``--json`` document."""
    result = DesignScanner(SourceSelection(root), layers).result
    return _DesignReport(result).to_json()
