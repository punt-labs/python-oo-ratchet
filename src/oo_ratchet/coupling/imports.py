"""Resolve a module's imports of other modules within the same package."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from .packagemodules import PackageModules


class ImportResolver:
    """Find which internal package modules a single module imports.

    Owns the module's own key and the package's module set, so absolute
    (``import pkg.foo``) and relative (``from . import foo``,
    ``from ..bar import x``) imports resolve to the same dotted keys the
    coupling graph uses. A bare ``import foo`` is the sibling ``foo.py`` only
    in a flat folder of scripts, never in a package.
    A ``None`` result means the import is external -- absence of an internal
    match is the resolver's contract.
    """

    _own_key: str
    _package: PackageModules
    _is_package: bool

    def __new__(
        cls, own_key: str, package: PackageModules, *, is_package: bool = False
    ) -> Self:
        """Resolve imports made by the module ``own_key`` of ``package``.

        ``is_package`` is true for a sub-package ``__init__``, keyed by the
        package itself, so a leading ``.`` names that package. The root
        ``__init__`` is keyed "__init__" and is treated like any module.
        """
        self = super().__new__(cls)
        self._is_package = is_package
        self._own_key = own_key
        self._package = package
        return self

    def internal_imports(self, tree: ast.Module) -> set[str]:
        """Return the internal module keys imported by ``tree``."""
        imported: set[str] = set()
        for node in ast.iter_child_nodes(tree):
            if isinstance(node, ast.Import):
                imported.update(self._plain(node))
            elif isinstance(node, ast.ImportFrom):
                imported.update(self._from(node))
        return imported

    def _plain(self, node: ast.Import) -> set[str]:
        out: set[str] = set()
        for alias in node.names:
            match = self._package.absolute(alias.name.split("."), self._own_key)
            if match is not None:
                out.add(match)
        return out

    def _from(self, node: ast.ImportFrom) -> set[str]:
        if node.level == 0:
            if node.module is None:
                return set()
            parts = node.module.split(".")
            found = {self._package.absolute(parts, self._own_key)}
            # ``from pkg import mod`` imports a module named by the alias.
            found.update(
                self._package.absolute([*parts, alias.name], self._own_key)
                for alias in node.names
                if alias.name != "*"
            )
            return {m for m in found if m is not None}
        if node.module is not None:
            match = self._relative_module(node.module, node.level)
            return {match} if match is not None else set()
        return self._relative_names(node.names, node.level)

    def _relative_module(self, module: str, level: int) -> str | None:
        parent = _parent(self._own_key, level, nested=self._nested())
        resolved = f"{parent}.{module}" if parent else module
        return self._other(resolved)

    def _other(self, key: str) -> str | None:
        """Return ``key`` when it is a module of the package other than this one.

        A relative name is the module its dots reach and no other: ``.types``
        in ``pkg/sub`` is never the root ``pkg/types.py``.
        """
        return key if key != self._own_key and key in self._package else None

    def _relative_names(self, names: list[ast.alias], level: int) -> set[str]:
        parent = _parent(self._own_key, level, nested=self._nested())
        out: set[str] = set()
        for alias in names:
            resolved = f"{parent}.{alias.name}" if parent else alias.name
            match = self._other(resolved)
            if match is not None:
                out.add(match)
        return out

    def _nested(self) -> bool:
        # A package ``__init__`` is keyed by the package itself, so ``.`` is it.
        # The root ``__init__`` is keyed "__init__", not by a package name.
        return self._is_package and self._own_key != "__init__"


def _parent(own_key: str, level: int, *, nested: bool) -> str:
    """Return the package a relative import of ``level`` dots names from ``own_key``.

    ``nested`` is true when ``own_key`` is a sub-package ``__init__``, which
    names its own package with a single dot.
    """
    drop = level - 1 if nested else level
    parts = own_key.split(".")
    return ".".join(parts[: max(len(parts) - drop, 0)])
