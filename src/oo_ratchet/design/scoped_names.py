"""What a name means at one point of a module."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.scopes import binding_counts, bound_names, module_nodes
from oo_ratchet.core.domain.type_reference import type_name

from .star_exports import StarExports
from .syntax_nodes import parameters, reach

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["Scope", "ScopedNames"]

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = (*_FUNCTIONS, ast.ClassDef, ast.Lambda)
_IMPORTS = (ast.Import, ast.ImportFrom)


@dataclass(frozen=True, slots=True)
class Scope:
    """What the scopes around one point of a module bind."""

    hidden: frozenset[str] = frozenset()
    """The names a function around the point binds other than by an import."""
    imported: Mapping[str, str] = field(default_factory=dict[str, str])
    """What each name a function around the point imports stands for."""
    inside: tuple[ast.ClassDef, ...] = ()
    class_body: bool = False

    def declaring(self, node: ast.AST) -> Scope:
        """Return this scope with what ``node`` itself is read under added."""
        if not isinstance(node, ast.Lambda):
            return self
        hidden = self.hidden | parameters(node.args)
        return replace(self, hidden=hidden, class_body=False)

    def body(self, node: ast.AST, imported: Mapping[str, str]) -> Scope:
        """Return the scope of the body of ``node``, which is read in this one.

        ``imported`` holds what the imports of a function ``node`` bind.
        """
        if isinstance(node, ast.ClassDef):
            return replace(self, inside=(*self.inside, node), class_body=True)
        if not isinstance(node, _FUNCTIONS):
            return self
        bound = [n for n in reach(node, _SCOPES) if not isinstance(n, _IMPORTS)]
        local = parameters(node.args).union(*map(bound_names, bound))
        hidden = (self.hidden - imported.keys()) | local
        seen = {**self.imported, **imported}
        return Scope(
            hidden=hidden,
            imported={k: v for k, v in seen.items() if k not in hidden},
            inside=self.inside,
        )


class ScopedNames:
    """Which project class a name means, where the scopes around it say.

    Imports, those inside a function too, star imports and re-exports are
    followed. A name a function binds any other way means no class.
    """

    _types: ProjectTypes
    _names: LayerImports
    _stars: StarExports
    _bound: dict[str, frozenset[str]]
    _imported: dict[str, dict[str, str]]

    def __new__(cls, index: ModuleIndex, types: ProjectTypes) -> Self:
        """Read what the modules of ``index`` bind; ``types`` finds classes."""
        self = super().__new__(cls)
        self._types = types
        self._names = LayerImports(index)
        self._stars = StarExports(index, types)
        self._bound = {}
        self._imported = {}
        for module in index.modules():
            self._read(module)
        return self

    def resolve(
        self, module: Module, expr: ast.expr, scope: Scope
    ) -> Declaration | None:
        """Return the class ``expr`` of ``module`` means in ``scope``, if one."""
        name = type_name(expr)
        head, dot, rest = name.partition(".")
        if head in scope.hidden:
            return None
        if head not in scope.imported:
            found = self._types.resolve(module, expr)
            if found is not None:
                return found
        here = self._names.canonical_name(module)
        target = scope.imported.get(head) or self._imported[here].get(head)
        if target is None:
            return self._starred(here, name)
        return self._absolute(module, target + dot + rest)

    def imports_in(self, module: Module, node: ast.AST) -> dict[str, str]:
        """Return what each name a function ``node`` imports stands for."""
        if not isinstance(node, _FUNCTIONS):
            return {}
        return self._targets(module, reach(node, _SCOPES))

    def _targets(self, module: Module, nodes: Iterable[ast.AST]) -> dict[str, str]:
        """Return what each name the imports among ``nodes`` bind stands for."""
        imports = [n for n in nodes if isinstance(n, _IMPORTS)]
        return dict(p for n in imports for p in self._types.import_targets(module, n))

    def _read(self, module: Module) -> None:
        here = self._names.canonical_name(module)
        nodes = module_nodes(module.tree)
        counts = binding_counts(nodes)
        self._bound[here] = frozenset(counts)
        targets = self._targets(module, nodes)
        self._imported[here] = {k: v for k, v in targets.items() if counts[k] == 1}

    def _absolute(self, module: Module, full: str) -> Declaration | None:
        """Return the class the full dotted name ``full`` means."""
        found = self._types.resolve(module, ast.Constant(full))
        if found is not None:
            return found
        base, _, last = full.rpartition(".")
        return self._starred(base, last)

    def _starred(self, base: str, name: str) -> Declaration | None:
        """Return the class ``name`` that module ``base`` takes from a star import.

        None when the module binds the name itself.
        """
        if name in self._bound.get(base, ()):
            return None
        taken = self._stars.taken(base)
        return next((d for d in taken if d.node.name == name), None)
