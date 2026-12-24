"""One aggregate coupling input, including the legacy single-file view."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path
from typing import Self

from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.coupling.packagemodules import PackageModules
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

    @cached_property
    def package(self) -> PackageModules:
        """Return the scanned modules as the package imports are resolved in."""
        source = self._source
        return PackageModules(self.modules, source.package_name, flat=source.flat)

    def resolver(self, py_file: Path) -> ImportResolver:
        """Return what resolves the imports written in ``py_file``."""
        return ImportResolver(
            self._source.key_for(py_file),
            self.package,
            is_package=py_file.name == "__init__.py",
        )

    @property
    def files(self) -> list[Path]:
        """Return selected files, not siblings of a legacy file target."""
        return [self._file] if self._file else self._source.files()
