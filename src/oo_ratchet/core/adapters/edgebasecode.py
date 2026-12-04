"""A package's modules and code at the merge base."""

from __future__ import annotations

from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.layers.scan import LayersScanError
from oo_ratchet.source_history import SourceHistory
from oo_ratchet.source_set import Source, SourceSelection
from oo_ratchet.sources import Sources

from .checkoutselection import CheckoutSelection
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

    def target(self, checkout: Path, ref: str) -> Path | Sources:
        """Return where the selected package is in ``checkout`` of ``ref``.

        A package that moved keeps its import name, so when it is not at its
        current path the one tracked top-level package of that name is used.
        Every historical root must stay inside ``checkout``.
        """
        selected = SourceSelection(self._src).target
        found = SourceHistory(selected).at_base(self._root, checkout, {})
        if isinstance(selected, Path) and isinstance(found, Path):
            if not found.is_dir():
                moved = self._moved(ref, selected.name)
                if moved is not None:
                    found = checkout / moved
        roots = found.roots if isinstance(found, Sources) else (found,)
        guard = CheckoutSelection(SourceSelection(self._src), self._root)
        for root in roots:
            if root.is_dir():
                guard.contained(root, checkout, ref)
        return found

    def _moved(self, ref: str, package: str) -> Path | None:
        """Return the base directory of the package named ``package``, if moved."""
        files = self._tracked_python(ref)
        try:
            found = self._top_level(files, package)
            self._refuse_several(found, package)
        except LayersScanError as exc:
            raise StateError(str(exc)) from exc
        return Path(found[0]) if found else None
