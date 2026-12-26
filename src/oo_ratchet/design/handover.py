"""Which expressions a syntax node hands a value on in."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from .syntax_nodes import annotation_names, of_kind

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["Handover"]

_CONTAINERS = (ast.Tuple, ast.List, ast.Set, ast.Dict)


class Handover:
    """What one node passes, returns, stores or annotates a value with.

    A value is passed as an argument or a default, returned, stored in a field,
    or held in a container of a module or a class. An annotation of a
    parameter, a field or a return names its classes. Only syntax is read
    here: no name is resolved.
    """

    _node: ast.AST
    _in_class: bool
    _in_function: bool

    def __new__(cls, node: ast.AST, *, in_class: bool, in_function: bool) -> Self:
        """Read ``node``.

        ``in_class`` says it is a statement of a class body, and
        ``in_function`` that it sits in the body of a function.
        """
        self = super().__new__(cls)
        self._node = node
        self._in_class = in_class
        self._in_function = in_function
        return self

    def expressions(self) -> list[ast.expr]:
        """Return each expression the node hands a value on in."""
        match self._node:
            case ast.Call() as call:
                return self._passed(call)
            case ast.Return(value=value):
                return self._held(value)
            case ast.Assign(targets=targets, value=value):
                return self._stored(targets, value)
            case ast.AnnAssign() as declared:
                return self._declared(declared)
            case ast.FunctionDef() | ast.AsyncFunctionDef() as function:
                return self._signature(function)
            case _:
                return []

    @classmethod
    def _passed(cls, node: ast.Call) -> list[ast.expr]:
        """Return what the call ``node`` is given."""
        return cls._each_held([*node.args, *(k.value for k in node.keywords)])

    def _declared(self, node: ast.AnnAssign) -> list[ast.expr]:
        """Return what an annotated assignment stores, and a field's annotation."""
        stored = self._stored([node.target], node.value)
        if not self._is_field([node.target]):
            return stored
        return stored + annotation_names(node.annotation)

    @classmethod
    def _signature(cls, node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.expr]:
        """Return what the annotations and defaults of ``node`` name."""
        args = node.args
        notes = [a.annotation for a in of_kind(ast.walk(args), ast.arg)]
        named = [e for n in [*notes, node.returns] for e in annotation_names(n)]
        defaults = [*args.defaults, *args.kw_defaults]
        return named + cls._each_held(defaults)

    def _is_field(self, targets: list[ast.expr]) -> bool:
        """Return whether one of ``targets`` is a field."""
        return self._in_class or any(isinstance(t, ast.Attribute) for t in targets)

    def _stored(
        self, targets: list[ast.expr], value: ast.expr | None
    ) -> list[ast.expr]:
        """Return what assigning ``value`` to ``targets`` stores.

        A field takes any value. Outside a function, so does an item of a
        container, and a name that is given a container.
        """
        if self._is_field(targets):
            return self._held(value)
        item = any(isinstance(t, ast.Subscript) for t in targets)
        kept = item or isinstance(value, _CONTAINERS)
        return self._held(value) if kept and not self._in_function else []

    @classmethod
    def _held(cls, value: ast.expr | None) -> list[ast.expr]:
        """Return the names ``value`` hands on: itself, or the class it builds.

        Containers, conditionals and ``or`` are looked through. A string is a
        string here, not a quoted name.
        """
        if isinstance(value, (ast.Name, ast.Attribute)):
            return [value]
        if isinstance(value, ast.Call):
            return [value.func]
        return cls._each_held(cls._parts(value))

    @classmethod
    def _each_held(cls, values: Iterable[ast.expr | None]) -> list[ast.expr]:
        """Return the names each of ``values`` hands on, in order."""
        return [e for value in values for e in cls._held(value)]

    @staticmethod
    def _parts(value: ast.expr | None) -> list[ast.expr]:
        """Return the values inside ``value`` that it hands on with itself."""
        if isinstance(value, (ast.Tuple, ast.List, ast.Set)):
            return value.elts
        if isinstance(value, ast.Dict):
            return [*filter(None, value.keys), *value.values]
        if isinstance(value, ast.IfExp):
            return [value.body, value.orelse]
        if isinstance(value, ast.BoolOp):
            return value.values
        return [value.value] if isinstance(value, ast.Starred) else []
