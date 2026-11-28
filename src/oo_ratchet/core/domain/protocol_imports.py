"""Unambiguous module-level imports of the standard Protocol markers."""

from __future__ import annotations

import ast
from collections import Counter
from typing import ClassVar, Self

from .modules import Module
from .project_types import ProjectTypes
from .receiver_bindings import ReceiverBindings


class ProtocolImports:
    """Match import spellings, never evaluate assignments or local scopes."""

    _MARKERS: ClassVar[frozenset[str]] = frozenset({"Protocol"})
    _MODULES: ClassVar[frozenset[str]] = frozenset({"typing", "typing_extensions"})

    _module: Module

    def __new__(cls, module: Module) -> Self:
        self = super().__new__(cls)
        self._module = module
        return self

    def names(self) -> set[str]:
        """Return markers whose every binding is an accepted import of one marker.

        A conditional pair such as ``try: from typing import Protocol`` /
        ``except ImportError: from typing_extensions import Protocol`` binds the
        name twice, both times to the marker, and is accepted; a binding that is
        not such an import makes the name ambiguous.
        """
        nodes = ProjectTypes._module_nodes(self._module.tree)
        counts = Counter(name for n in nodes for name in ReceiverBindings._names(n))
        sources: dict[tuple[str, str], list[str]] = {}
        for n in nodes:
            for bound, ref, source in self._imports(n):
                sources.setdefault((bound, ref), []).append(source)
        return {
            ref
            for (bound, ref), where in sources.items()
            if counts[bound] == len(where) == len(set(where))
        }

    @classmethod
    def _imports(cls, node: ast.AST) -> list[tuple[str, str, str]]:
        if isinstance(node, ast.Import):
            return cls._modules(node)
        return cls._members(node)

    @classmethod
    def _modules(cls, node: ast.Import) -> list[tuple[str, str, str]]:
        return [
            (a.asname or a.name, f"{a.asname or a.name}.{marker}", a.name)
            for a in node.names
            if a.name in cls._MODULES
            for marker in cls._MARKERS
        ]

    @classmethod
    def _members(cls, node: ast.AST) -> list[tuple[str, str, str]]:
        if (
            not isinstance(node, ast.ImportFrom)
            or node.level
            or node.module not in cls._MODULES
        ):
            return []
        return [
            (a.asname or a.name, a.asname or a.name, node.module)
            for a in node.names
            if a.name in cls._MARKERS
        ]
