"""Resolve project classes through explicit declarations and import spellings."""

from __future__ import annotations

import ast
from typing import Self

from .astnames import name_of
from .declaration import Declaration
from .layer_imports import LayerImports
from .modules import Module, ModuleIndex
from .scopes import binding_counts, bound_names, module_nodes
from .type_reference import type_name

# Bases that give a class no public method, so a lineage is whole without them.
_NEUTRAL_BASES = frozenset({"object", "Generic", "Protocol", "ABC"})


def _alias_prefix(name: str, aliases: dict[str, set[str]]) -> str:
    """Return the longest dotted prefix of ``name`` that is an alias, else ``""``."""
    parts = name.split(".")
    spellings = (".".join(parts[:i]) for i in range(len(parts), 0, -1))
    return next((s for s in spellings if s in aliases), "")


class ProjectTypes:
    """Index class names and static import/re-export edges, never value aliases."""

    _classes: dict[str, Declaration]
    _aliases: dict[str, set[str]]
    _names: LayerImports
    _ambiguous: set[str]

    def __new__(cls, index: ModuleIndex, declarations: list[Declaration]) -> Self:
        """Index the classes among ``declarations`` and the imports of ``index``."""
        self = super().__new__(cls)
        self._names = LayerImports(index)
        self._classes = {
            f"{self._names.name(d.module)}.{d.symbol}": d
            for d in declarations
            if d.kind == "class"
        }
        self._aliases = {}
        self._ambiguous = set()
        for module in index.modules():
            self._imports(module)
        return self

    def resolve(self, module: Module, node: ast.expr | None) -> Declaration | None:
        """Resolve a direct or quoted annotation/name to a project declaration."""
        name = type_name(node)
        local = f"{self._names.name(module)}.{name}"
        if self._is_ambiguous(local):
            return None
        return self._lookup(local) or self._lookup(name)

    def lineage(self, owner: Declaration) -> tuple[Declaration, ...] | None:
        """Return ``owner`` and every class it inherits from, nearest first.

        None when a base is neither a class of the tree nor one that gives no
        method: what the class inherits is then unknown.
        """
        pending, found = [owner], {owner.key: owner}
        for current in pending:
            node = current.node
            for base in node.bases if isinstance(node, ast.ClassDef) else []:
                parents = self._parents(current.module, base)
                if parents is None:
                    return None
                pending += [p for p in parents if p.key not in found]
                found.update((p.key, p) for p in parents)
        return tuple(found.values())

    def _parents(self, module: Module, base: ast.expr) -> list[Declaration] | None:
        """Return the class ``base`` names, or none for a base that adds no method.

        None when the base cannot be told.
        """
        named = base.value if isinstance(base, ast.Subscript) else base
        parent = self.resolve(module, named)
        if parent:
            return [parent]
        return [] if name_of(named) in _NEUTRAL_BASES else None

    def import_targets(self, module: Module, node: ast.AST) -> list[tuple[str, str]]:
        """Return each name an import binds with the full name it stands for."""
        if isinstance(node, ast.Import):
            targets = [a.name if a.asname else a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = self._names.base(module, node)
            targets = [f"{base}.{a.name}" for a in node.names]
        else:
            return []
        return list(zip(bound_names(node), targets, strict=True))

    def _is_ambiguous(self, name: str) -> bool:
        parts = name.split(".")
        return any(
            ".".join(parts[:i]) in self._ambiguous for i in range(1, len(parts) + 1)
        )

    def _lookup(self, name: str) -> Declaration | None:
        visited: set[str] = set()
        while name:
            if self._is_ambiguous(name):
                return None
            if name in self._classes:
                return self._classes[name]
            prefix = _alias_prefix(name, self._aliases)
            targets = self._aliases.get(prefix, set())
            if prefix in visited or len(targets) != 1:
                return None
            visited.add(prefix)
            name = next(iter(targets)) + name[len(prefix) :]
        return None

    def _imports(self, module: Module) -> None:
        prefix = self._names.name(module)
        nodes = module_nodes(module.tree)
        counts = binding_counts(nodes)
        self._ambiguous.update(
            f"{prefix}.{name}" for name, count in counts.items() if count > 1
        )
        for node in nodes:
            for bound, target in self.import_targets(module, node):
                self._aliases.setdefault(f"{prefix}.{bound}", set()).add(target)
