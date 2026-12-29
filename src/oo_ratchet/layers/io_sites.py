"""The IO modules a domain module reaches, by import, literal name or open."""

from __future__ import annotations

import ast
from typing import Self

from oo_ratchet.core.domain.domain_io import DomainIO
from oo_ratchet.core.domain.io_libraries import DOMAIN_IO, IoLibraries
from oo_ratchet.core.domain.modules import Module
from oo_ratchet.core.domain.targets import ImportTargets

from .dynamic import DynamicImports

OPEN = "builtins.open"


class _IoNames:
    """The names ``libraries`` counts as IO, outside ``package``."""

    _package: str
    _libraries: IoLibraries

    def __new__(cls, package: str, libraries: IoLibraries) -> Self:
        self = super().__new__(cls)
        self._package = package
        self._libraries = libraries
        return self

    def __contains__(self, name: object) -> bool:
        return (
            isinstance(name, str)
            and self._libraries.covers(name)
            and name != self._package
            and not name.startswith(self._package + ".")
        )


def io_names(
    module: Module, package: str, libraries: IoLibraries = DOMAIN_IO
) -> set[str]:
    """Return the IO module names ``module`` reaches, with ``builtins.open``.

    ``libraries`` are the IO module names counted; the gate uses the default.
    They are its static IO imports, literal dynamic IO imports and builtin
    ``open`` uses. Names inside ``package``, the scanned package, are never IO,
    whatever the package is called. Anything under ``if TYPE_CHECKING:`` does
    not count. ``builtins.open`` is an edge when called through ``builtins`` or
    an alias of it, or imported with ``from builtins import open``; a local
    ``open`` binding cannot shadow it.
    """
    io = _IoNames(package, libraries)
    type_only = ImportTargets.type_only(module.tree)
    static = DomainIO(module, libraries).targets()
    found = {name for name in static if name == OPEN or name in io}
    dynamic = DynamicImports(module.tree, io).targets()
    found.update(n for call, _, n in dynamic if id(call) not in type_only)
    if _opens(_runtime(module.tree, type_only)):
        found.add(OPEN)
    return found


def _runtime(tree: ast.Module, type_only: set[int]) -> list[ast.AST]:
    """Return the nodes of ``tree`` that are not under ``if TYPE_CHECKING:``."""
    return [n for n in ast.walk(tree) if id(n) not in type_only]


def _opens(nodes: list[ast.AST]) -> bool:
    aliases = _aliases(nodes)
    return any(_from_open(n) or _qualified_open(n, aliases) for n in nodes)


def _aliases(nodes: list[ast.AST]) -> set[str]:
    """Return the names a runtime ``import builtins [as b]`` binds."""
    return {"builtins"} | {
        a.asname or a.name
        for n in nodes
        if isinstance(n, ast.Import)
        for a in n.names
        if a.name == "builtins"
    }


def _from_open(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.ImportFrom)
        and node.module == "builtins"
        and not node.level
        and any(a.name == "open" for a in node.names)
    )


def _qualified_open(node: ast.AST, aliases: set[str]) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "open"
        and isinstance(func.value, ast.Name)
        and func.value.id in aliases
    )
