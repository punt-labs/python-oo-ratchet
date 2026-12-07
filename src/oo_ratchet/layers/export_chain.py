"""Follow a re-exported name through the package ``__init__`` files that bind it."""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping
from typing import Self

from oo_ratchet.core.domain.layer_violations import Site
from oo_ratchet.core.domain.modules import Module

from .exports import Origin, Reexports


class ExportChain:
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
            reexports = Reexports(module.tree, rows(module), trees)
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
