"""Find a package in a checkout of the merge base, wherever it moved to."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.layers.scan import LayersScanError
from oo_ratchet.source_history import SourceHistory
from oo_ratchet.source_set import SourceSelection
from oo_ratchet.sources import Sources

from .checkoutselection import CheckoutSelection
from .edgebasecode import BaseCode
from .edgemoved import MovedRoot


class BaseRoot(BaseCode):
    """Locate the package in a checkout of a ref and keep every read inside it."""

    def located(self, checkout: Path, ref: str) -> Path | Sources:
        """Return where the selected package is in ``checkout`` of ``ref``.

        A package that moved keeps its import name, so unless a namespace's
        portions were found where they are now, the one tracked package (or
        namespace root) of that name is used, wherever it is. A directory left
        at the package's current path does not make it the package. Several
        packages of the name are refused. Every root must stay inside
        ``checkout``.
        """
        selected = SourceSelection(self._src).target
        found = SourceHistory(selected).at_base(self._root, checkout, {})
        if not isinstance(found, Sources):
            found = self._moved(self._tracked_python(ref), selected, checkout, found)
        self._contain(found, checkout, ref)
        return found

    @staticmethod
    def _moved(
        files: list[PurePosixPath],
        selected: Path | Sources,
        checkout: Path,
        found: Path | Sources,
    ) -> Path | Sources:
        """Return the package's root in ``checkout``, else ``found``."""
        try:
            return MovedRoot.find(files, selected, checkout) or found
        except (LayersScanError, ValueError) as exc:
            raise StateError(str(exc)) from exc

    @staticmethod
    def _contain(found: Path | Sources, checkout: Path, ref: str) -> None:
        """Refuse a root of the package that reads outside ``checkout``."""
        roots = found.roots if isinstance(found, Sources) else (found,)
        for root in filter(Path.is_dir, roots):
            CheckoutSelection.contained(root, checkout, ref)
