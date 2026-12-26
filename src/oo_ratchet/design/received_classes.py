"""Which project classes a tree receives as a value, each name resolved."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from .handover import handed_on
from .scoped_names import Scope, ScopedNames
from .syntax_nodes import functions_in

if TYPE_CHECKING:
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["ReceivedClasses"]


class ReceivedClasses:
    """The project classes a tree receives, and those it builds only to call.

    A class is received when the tree hands it, or an instance it builds on
    the spot, on as a value (``Handover`` says where). A mention inside the
    class's own body does not count. ``ScopedNames`` says which class a name
    means; a name that means none says nothing.
    """

    _names: ScopedNames
    _received: set[tuple[str, str]]
    _spot_calls: set[int]

    def __new__(cls, index: ModuleIndex, types: ProjectTypes) -> Self:
        """Read every module of ``index``, finding classes with ``types``."""
        self = super().__new__(cls)
        self._names = ScopedNames(index, types)
        self._received = set()
        self._spot_calls = set()
        for module in index.modules():
            self._read(module)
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

    def _read(self, module: Module) -> None:
        pending: list[tuple[ast.AST, Scope]] = [(module.tree, Scope())]
        while pending:
            node, around = pending.pop()
            scope = around.declaring(node)
            self._note_received(module, node, scope)
            self._note_spot_call(module, node, scope)
            body = scope.body(node, self._names.imports_in(module, node))
            pending.extend(
                (child, body if isinstance(child, ast.stmt) else scope)
                for child in ast.iter_child_nodes(node)
            )

    def _note_received(self, module: Module, node: ast.AST, scope: Scope) -> None:
        for expr in handed_on(node, scope):
            owner = self._names.resolve(module, expr, scope)
            if owner is not None and owner.node not in scope.inside:
                self._received.add(owner.key)

    def _note_spot_call(self, module: Module, node: ast.AST, scope: Scope) -> None:
        func = node.func if isinstance(node, ast.Call) else None
        if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Call):
            return
        owner = self._names.resolve(module, func.value.func, scope)
        if owner is None or not isinstance(owner.node, ast.ClassDef):
            return
        if func.attr in {m.name for m in functions_in(owner.node.body)}:
            self._spot_calls.add(id(func.value.func))
