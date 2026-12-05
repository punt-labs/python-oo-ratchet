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


class BaseRoot(BaseCode):
    """Locate the package in a checkout of a ref and keep every read inside it."""

    def located(self, checkout: Path, ref: str) -> Path | Sources:
        """Return where the selected package is in ``checkout`` of ``ref``.

        A package that moved keeps its import name, so when it is not at its
        current path the one tracked top-level package of that name is used.
        Every historical root must stay inside ``checkout``.
        """
        selected = SourceSelection(self._src).target
        found = SourceHistory(selected).at_base(self._root, checkout, {})
        if self._absent(selected, found):
            found = self._moved(self._tracked_python(ref), selected, checkout, found)
        self._contain(found, checkout, ref)
        return found

    @staticmethod
    def _absent(selected: Path | Sources, found: Path | Sources) -> bool:
        """Return whether a plain package directory is not where it is now."""
        return (
            isinstance(selected, Path)
            and isinstance(found, Path)
            and not found.is_dir()
        )

    @classmethod
    def _moved(
        cls,
        files: list[PurePosixPath],
        selected: Path | Sources,
        checkout: Path,
        found: Path | Sources,
    ) -> Path | Sources:
        """Return the package's directory in ``checkout``, else ``found``."""
        name = SourceSelection(selected).package_name
        try:
            there = cls._top_level(files, name)
            cls._refuse_several(there, name)
        except LayersScanError as exc:
            raise StateError(str(exc)) from exc
        return checkout / there[0] if there else found

    @staticmethod
    def _contain(found: Path | Sources, checkout: Path, ref: str) -> None:
        """Refuse a root of the package that reads outside ``checkout``."""
        roots = found.roots if isinstance(found, Sources) else (found,)
        for root in filter(Path.is_dir, roots):
            CheckoutSelection.contained(root, checkout, ref)
