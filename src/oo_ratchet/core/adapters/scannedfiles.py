"""Reads the scanned files a gap's module names, by the scanner's own module keys."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from oo_ratchet.core.application.modelports import SourceFiles
    from oo_ratchet.core.domain.sourcetext import SourceRead


class ScannedFiles:
    """A ``SourceFiles`` that finds each requested module among the scanned files.

    A namespace selection makes module keys relative to each portion, so a
    dotted module cannot be mapped to a file by rule. The planner asks for the
    paths a module may live at (``a/b.py``, ``a/b/__init__.py``); this reads the
    files the scanner keyed by that module instead. ``modules`` maps each
    module key to its project-relative paths. A path that is itself a scanned
    file names itself. A scan that found no files names nothing, so nothing is read.
    """

    _inner: SourceFiles
    _modules: Mapping[str, Sequence[str]]
    _known: frozenset[str]

    def __new__(cls, inner: SourceFiles, modules: Mapping[str, Sequence[str]]) -> Self:
        """Wrap ``inner`` so that only the files listed in ``modules`` are read."""
        self = super().__new__(cls)
        self._inner = inner
        self._modules = modules
        self._known = frozenset(p for paths in modules.values() for p in paths)
        return self

    def read(self, paths: Sequence[str], max_bytes: int) -> SourceRead:
        """Return the excerpts of the scanned files ``paths`` name, up to a cap."""
        if not self._modules:
            return self._inner.read([], max_bytes)
        found: set[str] = set()
        for path in paths:
            if path in self._known:
                found.add(path)
            else:
                found.update(self._modules.get(self._module(path), ()))
        return self._inner.read(sorted(found), max_bytes)

    @staticmethod
    def _module(path: str) -> str:
        """Return the module key a requested path stands for."""
        parts = path.removesuffix(".py").split("/")
        if parts[-1] == "__init__" and len(parts) > 1:
            parts = parts[:-1]
        return ".".join(parts)
