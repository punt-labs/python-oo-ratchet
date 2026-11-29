"""Reads the scanned files a gap's module can be, whatever its key looks like."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from oo_ratchet.core.application.modelports import SourceFiles
    from oo_ratchet.core.domain.sourcetext import SourceRead


class ScannedFiles:
    """A ``SourceFiles`` that finds each requested module among the scanned paths.

    A namespace selection makes module keys relative to each portion, so a
    dotted module cannot be mapped to a file by rule. The planner asks for the
    paths a module may live at; this reads the scanned files whose dotted name
    ends in that module instead. ``src/app/kernel.py`` is ``kernel``,
    ``app.kernel`` and ``src.app.kernel``; a package's ``__init__.py`` is its
    package name. With no scanned paths, the request goes through unchanged.
    """

    _inner: SourceFiles
    _by_name: dict[str, list[str]]

    def __new__(cls, inner: SourceFiles, scanned: Sequence[str]) -> Self:
        self = super().__new__(cls)
        self._inner = inner
        self._by_name = {}
        for path in sorted(scanned):
            for name in cls._names(path):
                self._by_name.setdefault(name, []).append(path)
        return self

    @staticmethod
    def _names(path: str) -> list[str]:
        parts = path.removesuffix(".py").split("/")
        if parts[-1] == "__init__":
            parts = parts[:-1]
        return [".".join(parts[i:]) for i in range(len(parts))]

    def read(self, paths: Sequence[str], max_bytes: int) -> SourceRead:
        """Return the excerpts of the scanned files ``paths`` name, up to a cap."""
        if not self._by_name:
            return self._inner.read(paths, max_bytes)
        found = {p for path in paths for p in self._by_name.get(self._module(path), ())}
        return self._inner.read(sorted(found), max_bytes)

    @staticmethod
    def _module(path: str) -> str:
        """Return the dotted module a requested path stands for."""
        parts = path.removesuffix(".py").split("/")
        if parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts)
