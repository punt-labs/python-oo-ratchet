"""Which project classes a tree receives as a value, each name resolved."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.scopes import bound_names
from oo_ratchet.core.domain.type_reference import type_name

from .handover import Handover
from .syntax_nodes import functions_in, parameters, reach

if TYPE_CHECKING:
    from collections.abc import Iterable

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["ReceivedClasses"]

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = (*_FUNCTIONS, ast.ClassDef, ast.Lambda)

type _Scope = tuple[frozenset[str], tuple[ast.ClassDef, ...]]


class ReceivedClasses:
    """The project classes a tree receives, and those it builds only to call.

    A class is received when the tree hands it, or an instance it builds on
    the spot, on as a value (``Handover`` says where). A mention inside the
    class's own body does not count. Every name is resolved through the
    project ``types``; a name that resolves to no class, or that a local of an
    enclosing function shadows, says nothing.
    """

    _types: ProjectTypes
    _received: set[tuple[str, str]]
    _spot_calls: set[int]

    def __new__(cls, modules: Iterable[Module], types: ProjectTypes) -> Self:
        """Read every module of one scan, resolving names with ``types``."""
        self = super().__new__(cls)
        self._types = types
        self._received = set()
        self._spot_calls = set()
        for module in modules:
            self._read(module, module.tree, (frozenset(), ()))
        return self

    def receives(self, module: Module, name: str) -> bool:
        """Return whether the top-level class ``name`` of ``module`` is received."""
        return (module.key, name) in self._received

    @property
    def spot_calls(self) -> frozenset[int]:
        """Return the ``id`` of the ``Name`` in each ``Name().method(...)``.

        ``Name`` resolves to a project class that defines ``method``.
        """
        return frozenset(self._spot_calls)

    def _read(self, module: Module, node: ast.AST, scope: _Scope) -> None:
        self._note_received(module, node, scope)
        self._note_spot_call(module, node, scope)
        shadowed, inside = scope
        if isinstance(node, ast.ClassDef):
            inside = (*inside, node)
        body = self._within(node, shadowed), inside
        outside = shadowed, inside
        for child in ast.iter_child_nodes(node):
            self._read(module, child, body if self._in_body(node, child) else outside)

    def _note_received(self, module: Module, node: ast.AST, scope: _Scope) -> None:
        shadowed, inside = scope
        handover = Handover(
            node,
            in_class=bool(inside) and node in inside[-1].body,
            in_function=bool(shadowed),
        )
        for expr in handover.expressions():
            owner = self._resolve(module, expr, shadowed)
            if owner is not None and owner.node not in inside:
                self._received.add(owner.key)

    def _resolve(
        self, module: Module, expr: ast.expr, shadowed: frozenset[str]
    ) -> Declaration | None:
        if type_name(expr).partition(".")[0] in shadowed:
            return None
        return self._types.resolve(module, expr)

    def _note_spot_call(self, module: Module, node: ast.AST, scope: _Scope) -> None:
        func = node.func if isinstance(node, ast.Call) else None
        if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Call):
            return
        owner = self._resolve(module, func.value.func, scope[0])
        if owner is None or not isinstance(owner.node, ast.ClassDef):
            return
        if func.attr in {m.name for m in functions_in(owner.node.body)}:
            self._spot_calls.add(id(func.value.func))

    @staticmethod
    def _within(node: ast.AST, shadowed: frozenset[str]) -> frozenset[str]:
        """Return the names shadowed in the body of ``node``.

        A module-level statement shadows nothing. A function or lambda body
        holds ``""`` too, so that it never reads as module level.
        """
        if isinstance(node, ast.Lambda):
            return shadowed.union(parameters(node.args), {""})
        if not isinstance(node, _FUNCTIONS):
            return shadowed
        local = [name for n in reach(node, _SCOPES) for name in bound_names(n)]
        return shadowed.union(parameters(node.args), local, {""})

    @staticmethod
    def _in_body(node: ast.AST, child: ast.AST) -> bool:
        """Return whether ``child`` of ``node`` is part of its body."""
        if isinstance(node, ast.Lambda):
            return child is node.body
        return isinstance(child, ast.stmt)
