"""One aggregate coupling input, including the legacy single-file view."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path
from typing import Self

from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.source_set import Source, SourceSelection


class CouplingTree:
    """Own discovery of the files a coupling scan covers."""

    _source: SourceSelection
    _file: Path | None

    def __new__(cls, target: Source) -> Self:
        """Select the source files of ``target`` and its namespace."""
        self = super().__new__(cls)
        source = SourceSelection(target)
        self._file = source.file
        self._source = SourceSelection(self._file.parent if self._file else source)
        return self

    @property
    def source(self) -> SourceSelection:
        """Return the namespace-wide source selection."""
        return self._source

    @property
    def is_file(self) -> bool:
        """Return whether the target is one legacy file, not a package tree."""
        return self._file is not None

    @cached_property
    def modules(self) -> frozenset[str]:
        """Return every namespace-relative module key."""
        return frozenset(map(self._source.key_for, self._source.files()))

    def resolver(self, py_file: Path) -> ImportResolver:
        """Return what resolves the imports written in ``py_file``.

        A tree with no ``__init__.py`` at its root and no declared namespace
        is a flat folder of scripts: only there is a bare ``import sibling``
        the sibling.
        """
        flat = self._source.namespace is None and "__init__" not in self.modules
        return ImportResolver(
            self._source.key_for(py_file),
            self.modules,
            self._source.package_name,
            is_package=py_file.name == "__init__.py",
            flat=flat,
        )

    @property
    def files(self) -> list[Path]:
        """Return selected files, not siblings of a legacy file target."""
        return [self._file] if self._file else self._source.files()
