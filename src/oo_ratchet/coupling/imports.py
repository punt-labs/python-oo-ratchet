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
        found = self._relative(node) if node.level else self._absolute(node)
        return {key for key in found if key is not None}

    def _absolute(self, node: ast.ImportFrom) -> set[str | None]:
        if node.module is None:
            return set()
        parts = node.module.split(".")
        root = self._other("__init__") if self._package.is_root(parts) else None
        found = {self._package.absolute(parts, self._own_key)}
        for alias in node.names:
            # ``from pkg import mod`` imports a module named by the alias; any
            # other name is read from the package's initializer.
            named = self._package.absolute([*parts, alias.name], self._own_key)
            found.add(named if named is not None else root)
        return found

    def _relative(self, node: ast.ImportFrom) -> set[str | None]:
        """Return what ``from .pkg import name`` imports.

        A name that is a module of the package is that module. Any other name
        is read from the package's ``__init__``, so the import is of that.
        """
        parent = _parent(self._own_key, node.level, nested=self._nested())
        package = ".".join(part for part in (parent, node.module) if part)
        initializer = self._other(package or "__init__")
        found = {initializer} if node.module else set[str | None]()
        for alias in node.names:
            key = f"{package}.{alias.name}" if package else alias.name
            found.add(self._other(key) or initializer)
        return found

    def _other(self, key: str) -> str | None:
        """Return ``key`` when it is a module of the package other than this one.

        A relative name is the module its dots reach and no other: ``.types``
        in ``pkg/sub`` is never the root ``pkg/types.py``.
        """
        return key if key != self._own_key and key in self._package else None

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
