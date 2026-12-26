"""What a name means at one point of a module, and what hides it there."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.scopes import binding_counts, bound_names, module_nodes
from oo_ratchet.core.domain.type_reference import type_name

from .star_exports import StarExports
from .syntax_nodes import of_kind, parameters, reach

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["Scope", "ScopedNames"]

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = (*_FUNCTIONS, ast.ClassDef, ast.Lambda)
_IMPORTS = (ast.Import, ast.ImportFrom)
_UNBINDING = (*_IMPORTS, ast.Global, ast.Nonlocal)


def _rebound_globals(tree: ast.Module) -> frozenset[str]:
    """Return the module names a function of ``tree`` rebinds through ``global``."""
    functions = [n for n in ast.walk(tree) if isinstance(n, _FUNCTIONS)]
    scopes = [reach(function, _SCOPES) for function in functions]
    return frozenset[str]().union(*(_globals(s) & _bound(s) for s in scopes))


def _globals(nodes: list[ast.AST]) -> frozenset[str]:
    """Return the names ``nodes`` declare ``global``."""
    return frozenset(n for g in of_kind(nodes, ast.Global) for n in g.names)


def _bound(nodes: Iterable[ast.AST]) -> frozenset[str]:
    """Return the names ``nodes`` bind other than by an import."""
    binding = [n for n in nodes if not isinstance(n, _UNBINDING)]
    return frozenset(name for n in binding for name in bound_names(n))


@dataclass(frozen=True, slots=True)
class Scope:
    """What the scopes around one point of a module bind."""

    hidden: frozenset[str] = frozenset()
    """The names a function or type parameter around the point binds."""
    imported: Mapping[str, str] = field(default_factory=dict[str, str])
    """What each name a function around the point imports stands for."""
    inside: tuple[ast.ClassDef, ...] = ()
    class_names: frozenset[str] = frozenset()
    """The names the class body the point is in binds."""
    class_body: bool = False

    def hides(self, name: str) -> bool:
        """Return whether ``name`` here is not what the module binds it to."""
        return name in self.hidden or name in self.class_names

    def declaring(self, node: ast.AST) -> Scope:
        """Return this scope with what ``node`` itself is read under added."""
        if isinstance(node, ast.Lambda):
            hidden = self.hidden | parameters(node.args)
            return replace(
                self, hidden=hidden, class_names=frozenset(), class_body=False
            )
        if not isinstance(node, (*_FUNCTIONS, ast.ClassDef)):
            return self
        kinds = (ast.TypeVar, ast.TypeVarTuple, ast.ParamSpec)
        own = {p.name for p in node.type_params if isinstance(p, kinds)}
        return replace(self, hidden=self.hidden | own)

    def body(self, node: ast.AST, imported: Mapping[str, str]) -> Scope:
        """Return the scope of the body of ``node``, which is read in this one.

        ``imported`` holds what the imports of a function ``node`` bind. A
        class body's names are not seen in the bodies of its methods.
        """
        if isinstance(node, ast.ClassDef):
            return replace(
                self,
                inside=(*self.inside, node),
                class_names=_bound(reach(node, _SCOPES)),
                class_body=True,
            )
        if not isinstance(node, _FUNCTIONS):
            return self
        nodes = reach(node, _SCOPES)
        local = (_bound(nodes) | parameters(node.args)) - _globals(nodes)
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
    followed. A name that a function, a class body or a type parameter
    binds any other way means no class, and so does a module name a function
    rebinds through ``global``.
    """

    _types: ProjectTypes
    _names: LayerImports
    _stars: StarExports
    _bound: dict[str, frozenset[str]]
    _imported: dict[str, dict[str, str]]
    _rebound: set[tuple[str, str]]

    def __new__(cls, index: ModuleIndex, types: ProjectTypes) -> Self:
        """Read what the modules of ``index`` bind; ``types`` finds classes."""
        self = super().__new__(cls)
        self._types = types
        self._names = LayerImports(index)
        self._stars = StarExports(index, types)
        self._bound = {}
        self._imported = {}
        self._rebound = set()
        for module in index.modules():
            self._read(module)
        return self

    def resolve(
        self, module: Module, expr: ast.expr, scope: Scope
    ) -> Declaration | None:
        """Return the class ``expr`` of ``module`` means in ``scope``, if one."""
        head = type_name(expr).partition(".")[0]
        here = self._names.canonical_name(module)
        if scope.hides(head) or (here, head) in self._rebound:
            return None
        found = self._meant(module, expr, scope)
        if found is None:
            return None
        home = self._names.canonical_name(found.module)
        return None if (home, found.symbol) in self._rebound else found

    def _meant(
        self, module: Module, expr: ast.expr, scope: Scope
    ) -> Declaration | None:
        """Return the class the module or an import binds the name ``expr`` to."""
        name = type_name(expr)
        head, dot, rest = name.partition(".")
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
        rebound = _rebound_globals(module.tree)
        self._rebound.update((here, name) for name in rebound)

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
