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

        A package is the one top-level regular package of its import name;
        several are ambiguous and raise ``LayersScanError``. A namespace is
        every outermost directory of that name holding Python, outside any
        regular package.
        """
        name = SourceSelection(selected).package_name
        if isinstance(selected, Sources):
            return cls._namespace(files, name, checkout)
        return cls._package(files, name, checkout)

    @classmethod
    def _namespace(
        cls, files: list[PurePosixPath], name: str, checkout: Path
    ) -> Sources | None:
        there = cls._portions(files, name)
        return Sources(tuple(checkout / d for d in there), name) if there else None

    @classmethod
    def _package(
        cls, files: list[PurePosixPath], name: str, checkout: Path
    ) -> Path | None:
        there = cls._top_level(files, name)
        cls._refuse_several(there, name)
        return checkout / there[0] if there else None

    @staticmethod
    def _portions(files: list[PurePosixPath], name: str) -> list[PurePosixPath]:
        """Return the directories named ``name`` that can be top-level portions.

        One that sits inside a regular package is that package's submodule
        path, not an import root; one inside another portion is part of it.
        """
        inits = BaseModules._initializers(files)
        roots = MovedRoot._outermost(MovedRoot._named(files, name), inits)
        return sorted(MovedRoot._outermost(roots, roots))

    @staticmethod
    def _named(files: list[PurePosixPath], name: str) -> set[PurePosixPath]:
        return {p for f in files for p in f.parents if p.name == name}

    @staticmethod
    def _outermost(
        dirs: set[PurePosixPath], blockers: set[PurePosixPath]
    ) -> set[PurePosixPath]:
        """Return the ``dirs`` with no ancestor among the ``blockers``."""
        return {d for d in dirs if blockers.isdisjoint(d.parents)}
