"""The private attributes a method reads off objects whose class its code says."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self, cast

from oo_ratchet.core.domain.astnames import name_of, receiver_of
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.receiver_bindings import receiver_binding_counts

from .field_types import declared_type, direct_types
from .receiver_types import known_receivers
from .syntax_nodes import of_kind, reach
from .trading_pairs import is_private

if TYPE_CHECKING:
    from collections import Counter

    from oo_ratchet.core.domain.astnames import Method
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["PrivateReads"]

_CLASS_HOOKS = frozenset({"__new__", "__init_subclass__"})
"""The methods whose first parameter is the class, with no decorator."""

_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
"""The nodes whose insides may bind a name of the method again."""

type _Known = dict[str, Declaration | None]
"""For each name a method binds: the project class it is, when the code says."""


class PrivateReads:
    """Read which private attributes of which project classes a method reads.

    The object is followed through an annotated parameter or local, a
    constructor call, a field of a declared type or the class name itself.
    """

    _types: ProjectTypes

    def __new__(cls, types: ProjectTypes) -> Self:
        """Read methods against the classes ``types`` can resolve."""
        self = super().__new__(cls)
        self._types = types
        return self

    def of(
        self, method: Declaration, owner: Declaration
    ) -> list[tuple[Declaration, str]]:
        """Return the class and name of each private attribute ``method`` reads.

        ``owner`` is the class that holds it. Functions, lambdas and classes
        inside the method are not read: a name may mean something else there.
        """
        known = self._known(method)
        own = _own_names(method)
        reached = [
            (self._receiver_class(node.value, owner, known, own), node.attr)
            for node in of_kind(reach(method.node, _SCOPES), ast.Attribute)
            if is_private(node.attr)
        ]
        return [(found, name) for found, name in reached if found]

    def _known(self, method: Declaration) -> _Known:
        """Return every name ``method`` binds, with its class when written."""
        bound = receiver_binding_counts(method)
        return (
            dict.fromkeys(bound)
            | self._parameters(method, bound)
            | known_receivers(method, self._types)
        )

    def _parameters(self, method: Declaration, bound: Counter[str]) -> _Known:
        """Return the class each parameter is annotated as, optional ones too.

        A parameter ``method`` binds again is left out.
        """
        return {
            p.arg: self._class_named(method.module, p.annotation)
            for p in FunctionShape(method).parameters()
            if bound[p.arg] == 1
        }

    def _receiver_class(
        self, value: ast.expr, owner: Declaration, known: _Known, own: set[str]
    ) -> Declaration | None:
        """Return the class ``value`` is, or is an instance of, when code says so."""
        match value:
            case ast.Name(id=name):
                if name in known:
                    return known[name]
                return self._types.resolve(owner.module, value)
            case ast.Attribute(value=ast.Name(id=name), attr=field) if name in own:
                noted = declared_type(owner.node, field)
                return self._class_named(owner.module, noted)
            case _:
                return None

    def _class_named(
        self, module: Module, noted: ast.expr | None
    ) -> Declaration | None:
        """Return the one project class the annotation ``noted`` says."""
        named = [] if noted is None else direct_types(noted)
        found = list(filter(None, (self._types.resolve(module, t) for t in named)))
        return found[0] if len(found) == 1 else None


def _own_names(method: Declaration) -> set[str]:
    """Return the names under which ``method`` means an object of its class.

    ``self``, unless it is a parameter other than the receiver. ``cls`` only as
    the first parameter of a class method.
    """
    node = cast("Method", method.node)
    receiver = receiver_of(node)
    first = receiver.arg if receiver else ""
    own = {"self"} - {p.arg for p in FunctionShape(method).parameters()} | {first}
    marked = any(name_of(d) == "classmethod" for d in node.decorator_list)
    if first == "cls" and not (marked or node.name in _CLASS_HOOKS):
        own.discard("cls")
    return own - {""}
