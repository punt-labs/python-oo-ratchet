"""A package's modules at the merge base."""

from __future__ import annotations

from pathlib import Path
from typing import Self

from oo_ratchet.source_set import Source

from .edgemodules import BaseModules


class BaseCode(BaseModules):
    """Name the package's modules at a ref."""

    _root: Path
    _src: Source

    def __new__(cls, root: Path, src: Source) -> Self:
        """Bind the repository ``root`` and the scanned package ``src``."""
        self = super().__new__(cls, root, src)
        self._root = root.resolve()
        self._src = src
        return self
