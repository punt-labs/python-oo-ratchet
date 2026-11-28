"""Open one tree for a shadow scan: the source selection and its OO scorer."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.oo.scorer import Scorer
from oo_ratchet.source_set import SourceSelection

from .shadow_scan import ShadowScan

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.source_set import Source


class ShadowTrees:
    """Build the shadow scan of a tree from the concrete source and scorer."""

    @staticmethod
    def scan(
        source: Source,
        repo: Path,
        layers: Path | None,
        *,
        package_name: str | None = None,
    ) -> ShadowScan:
        """Return the scan of ``source`` inside ``repo``."""
        tree = SourceSelection(source)
        return ShadowScan(
            tree, repo, layers, Scorer(tree, repo), package_name=package_name
        )
