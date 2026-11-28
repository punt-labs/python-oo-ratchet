"""Choose what the design gate scans: one tree, or both sides of a merge base."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.source_set import SourceSelection

from .legacy_shadow import LegacyShadow
from .namespace_shadow import NamespaceShadow
from .report import DesignReport
from .scanner import DesignScanner

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.source_set import Source

    from .shadow_report import ShadowReport


class DesignInput:
    """Hand the design gate the report of the scan its flags ask for."""

    @staticmethod
    def report(
        source: Source, layers: Path | None, ref: str | None
    ) -> DesignReport | ShadowReport:
        """Return the plain scan, or with ``ref`` the merge-base comparison."""
        selection = SourceSelection(source)
        if ref is None:
            return DesignReport(DesignScanner(selection, layers).result)
        return selection.select(
            lambda path: LegacyShadow(path, layers, ref).report,
            lambda _: NamespaceShadow(selection, layers, ref).report,
        )
