"""The import edges of a package's code at the merge base, from a detached checkout."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_edges import Edge
from oo_ratchet.layers.scan import LayerScan, LayersScanError
from oo_ratchet.source_history import SourceHistory
from oo_ratchet.source_set import Source, SourceSelection

from .edgemodules import BaseModules
from .scratchtree import GitScratchTree


class BaseCode(BaseModules):
    """Name the package's modules at a ref, and scan its code under each config."""

    _root: Path
    _src: Source

    def __new__(cls, root: Path, src: Source) -> Self:
        self = super().__new__(cls, root, src)
        self._root = root.resolve()
        return self

    def violations(
        self, ref: str, configs: Sequence[LayerConfig]
    ) -> tuple[frozenset[Edge], ...] | None:
        """Return the violating edges of the code at ``ref`` under each config.

        The package is read at the directory the work tree selects, in a
        detached checkout of ``ref``. A package that is not there gives
        ``None``: nothing can be proved about it.
        """
        selected = SourceSelection(self._src).target
        with GitScratchTree(self._root).open(ref) as checkout:
            target = SourceHistory(selected).at_base(self._root, checkout.root, {})
            try:
                return tuple(
                    LayerScan(SourceSelection(target), config).edges
                    for config in configs
                )
            except LayersScanError:
                return None
