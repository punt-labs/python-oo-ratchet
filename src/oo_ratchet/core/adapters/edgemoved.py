"""Find where a package or namespace root went, by import name."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from oo_ratchet.source_set import SourceSelection
from oo_ratchet.sources import Sources

from .edgemodules import BaseModules


class MovedRoot(BaseModules):
    """Name the one directory of a ref that holds the selected package."""

    @classmethod
    def find(
        cls, files: list[PurePosixPath], selected: Path | Sources, checkout: Path
    ) -> Path | Sources | None:
        """Return the selection's root in ``checkout``, or ``None`` if absent.

        A package is the one top-level regular package of its import name; a
        namespace is the one outermost directory of that name holding Python.
        Several are ambiguous and raise ``LayersScanError``.
        """
        name = SourceSelection(selected).package_name
        if isinstance(selected, Sources):
            there = cls._portions(files, name)
        else:
            there = cls._top_level(files, name)
        cls._refuse_several(there, name)
        if not there:
            return None
        root = checkout / there[0]
        return Sources((root,), name) if isinstance(selected, Sources) else root

    @staticmethod
    def _portions(files: list[PurePosixPath], name: str) -> list[PurePosixPath]:
        """Return the outermost directories named ``name`` that hold Python."""
        holders = {p for f in files for p in f.parents if p.name == name}
        return sorted(d for d in holders if holders.isdisjoint(d.parents))
