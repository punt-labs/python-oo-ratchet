"""A package's modules and code at the merge base."""

from __future__ import annotations

from pathlib import Path
from typing import Self

from oo_ratchet.source_history import SourceHistory
from oo_ratchet.source_set import Source, SourceSelection
from oo_ratchet.sources import Sources

from .edgemodules import BaseModules


class BaseCode(BaseModules):
    """Name the package's modules at a ref and find its code in a checkout of it."""

    _root: Path
    _src: Source

    def __new__(cls, root: Path, src: Source) -> Self:
        self = super().__new__(cls, root, src)
        self._root = root.resolve()
        self._src = src
        return self

    def target(self, checkout: Path) -> Path | Sources:
        """Return where the selected package is in ``checkout`` of the base."""
        selected = SourceSelection(self._src).target
        return SourceHistory(selected).at_base(self._root, checkout, {})
