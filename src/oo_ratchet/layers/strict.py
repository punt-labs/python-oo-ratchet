"""The layers gate's edge extractor: every edge the design check can miss."""

from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Callable, Mapping
from functools import partial
from typing import Self

from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_violations import LayerViolations, Site
from oo_ratchet.core.domain.modules import Module, ModuleIndex

from .dynamic import DynamicImports

type Origin = tuple[str, str]


class _Reexports:
    """Collect every import in an ``__init__``, wherever it sits and whatever follows.

    A name imported from a package counts as an import of each module the
    package's ``__init__`` binds that name from on any path: imports anywhere in
    the file count (module scope, any nested block, function bodies), and no
    rebinding, ``del``, annotation or ``__all__`` ever removes one. A wildcard
    ``from X import *`` makes every name imported from the package an import of
    ``X`` too. The result may name a dependency the code never makes; the
    author restructures, the gate never passes a forbidden import.
    """

    _named: defaultdict[str, set[Origin]]
    _wildcards: set[str]

    def __new__(
        cls,
        tree: ast.Module,
        rows: list[tuple[Site, str, str]],
        trees: Mapping[str, ast.Module],
    ) -> Self:
        """Index the imports of the ``__init__`` tree ``tree``.

        ``rows`` holds each import's resolved target; ``trees`` holds the
        package's modules by name.
        """
        self = super().__new__(cls)
        resolved: defaultdict[int, dict[str, str]] = defaultdict(dict)
        for node, symbol, target in rows:
            resolved[id(node)][symbol] = target
        self._named = defaultdict(set)
        self._wildcards = set()
        for item in ast.walk(tree):
            if isinstance(item, ast.ImportFrom):
                self._from(item, resolved[id(item)])
            elif isinstance(item, ast.Import):
                self._import(item, trees)
        return self

    def get(self, name: str) -> frozenset[Origin]:
        """Return every ``(module, original name)`` ``name`` can come from."""
        wild = {(module, name) for module in self._wildcards}
        return frozenset(self._named.get(name, set()) | wild)

    def _from(self, node: ast.ImportFrom, found: dict[str, str]) -> None:
        if "*" in found:
            self._wildcards.add(found["*"])
        for alias in node.names:
            if alias.name in found and alias.name != "*":
                bound = alias.asname or alias.name
                self._named[bound].add((found[alias.name], alias.name))

    def _import(self, node: ast.Import, trees: Mapping[str, ast.Module]) -> None:
        for alias in node.names:
            if alias.asname and alias.name in trees:
                self._named[alias.asname].add((alias.name, ""))


class _ExportChain:
    """Resolve ``from pkg import X`` to every module that can define ``X``.

    Each package ``__init__`` on the way may bind ``X`` to several origins (one
    per branch); every origin is followed, until no new origin appears, and each module
    reached is an edge the importer depends on.
    """

    _modules: Mapping[str, Module]
    _trees: dict[str, ast.Module]
    _rows: Callable[[Module], list[tuple[Site, str, str]]]

    def __new__(
        cls,
        modules: Mapping[str, Module],
        rows: Callable[[Module], list[tuple[Site, str, str]]],
    ) -> Self:
        """Bind the package's modules and the function listing a module's imports."""
        self = super().__new__(cls)
        self._modules = modules
        self._rows = rows
        self._trees = {name: m.tree for name, m in modules.items()}
        return self

    def follow(self, start: Origin) -> list[str]:
        """Return the modules reached by following the ``start`` name onward."""
        modules, rows, trees = self._modules, self._rows, self._trees

        def origins(origin: Origin) -> frozenset[Origin]:
            """Return where ``origin``'s symbol is bound, in other modules."""
            target, symbol = origin
            module = modules.get(target)
            if module is None or not module.is_package:
                return frozenset()
            reexports = _Reexports(module.tree, rows(module), trees)
            return frozenset(o for o in reexports.get(symbol) if o[0] != target)

        return _reach(start, origins)


def _reach(start: Origin, origins: Callable[[Origin], frozenset[Origin]]) -> list[str]:
    """Return the modules reached from ``start``, one hop of ``origins`` at a time.

    Each round follows every new origin once, in order; an origin already seen
    is not followed again, so a cycle ends.
    """
    reached: list[str] = []
    seen: set[Origin] = set()
    frontier = [start]
    while frontier:
        fresh = (
            origin
            for here in frontier
            for origin in origins(here)
            if origin not in seen
        )
        frontier = list(dict.fromkeys(fresh))
        seen.update(frontier)
        reached.extend(module for module, _ in frontier)
    return reached


class StrictViolations(LayerViolations):
    """Design-check edges plus re-export hops and literal dynamic imports.

    ``from pkg import X`` where a package ``__init__`` re-exports ``X`` from
    another module is an edge to the module that defines ``X``, not only to the
    package: following the re-export reports the true target layer, where
    counting every layer the root imports would flag edges nobody wrote.
    ``importlib.import_module("pkg.a")`` and ``__import__("pkg.a")`` with a
    string literal are edges too. Computed names and attribute access on an
    imported package are out of scope.
    """

    _by_name: dict[str, Module]
    _chain: _ExportChain

    def __new__(cls, index: ModuleIndex, config: LayerConfig) -> Self:
        """Bind the index and layer table, and index the modules by canonical name."""
        self = super().__new__(cls, index, config)
        self._by_name = {self.name(m): m for m in index.modules()}
        self._chain = _ExportChain(
            self._by_name, partial(LayerViolations.targets, self)
        )
        return self

    def targets(self, module: Module) -> list[tuple[Site, str, str]]:
        """Return the design check's edges plus re-exported and dynamic ones."""
        rows = super().targets(module)
        for node, symbol, target in list(rows):
            rows.extend(
                (node, symbol, hop) for hop in self._chain.follow((target, symbol))
            )
        rows.extend(DynamicImports(module.tree, self._by_name).targets())
        return rows
