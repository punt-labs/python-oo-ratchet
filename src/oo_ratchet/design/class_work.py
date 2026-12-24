"""What a class does besides being built: its methods, fields and state."""

from __future__ import annotations

import ast
from typing import ClassVar, Self

from oo_ratchet.core.domain.astnames import (
    Method,
    is_classvar,
    is_property,
    is_static_or_class,
)

__all__ = ["ClassWork"]


def _changes(node: ast.AST) -> bool:
    """Return whether ``node`` assigns, deletes or calls into a field of ``self``.

    A call counts when its result is dropped: ``self._seen.add(x)``.
    """
    if isinstance(node, ast.Expr):
        func = getattr(node.value, "func", None)
        return _is_field(getattr(func, "value", None))
    stored = isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del))
    target = node.value if isinstance(node, ast.Subscript) else node
    return stored and _is_field(target)


def _is_field(node: object) -> bool:
    """Return whether ``node`` is ``self.<name>``."""
    owner = node.value if isinstance(node, ast.Attribute) else None
    return isinstance(owner, ast.Name) and owner.id == "self"


def _declared(node: ast.ClassDef) -> set[str]:
    """Return the fields the body of ``node`` annotates, class variables aside."""
    annotated = [n for n in node.body if isinstance(n, ast.AnnAssign)]
    fields = [n for n in annotated if not is_classvar(n.annotation)]
    return {n.target.id for n in fields if isinstance(n.target, ast.Name)}


class ClassWork:
    """The methods of one class, split into its constructors and the rest."""

    BUILDERS: ClassVar[frozenset[str]] = frozenset(
        {"__init__", "__new__", "__post_init__"}
    )

    _builders: list[Method]
    _methods: list[Method]
    _declared: set[str]

    def __new__(cls, node: ast.ClassDef) -> Self:
        """Read the methods and declared fields of the class ``node``."""
        self = super().__new__(cls)
        defs = [
            n
            for n in node.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        self._builders = [n for n in defs if n.name in cls.BUILDERS]
        self._methods = [n for n in defs if n.name not in cls.BUILDERS]
        self._declared = _declared(node)
        return self

    def entry(self) -> Method | None:
        """Return the one public instance method, when every other is private.

        None when the class has a special method, no public method or several,
        or when the public one is a property, a static or a class method.
        """
        public = [m for m in self._methods if not m.name.startswith("_")]
        if len(public) != 1 or any(m.name.startswith("__") for m in self._methods):
            return None
        only = public[0]
        return None if is_property(only) or is_static_or_class(only) else only

    def is_one_method(self) -> bool:
        """Return whether the class has one method besides its constructors."""
        return len(self._methods) == 1

    def as_function(self, fields: int) -> str:
        """Return what the class is when every use builds it for one call.

        ": a function" for a constructor and one method. For one public method
        with private helpers, a clause that says so, when the class holds at
        most ``fields`` fields and no method changes one. Otherwise "".
        """
        if len(self._methods) == 1:
            return ": a function" if self._builders else ""
        if len(self._fields()) > fields or self._keeps_state():
            return ""
        return " and no method changes a field: a function and its helpers"

    def _fields(self) -> set[str]:
        """Return the fields the class declares or its constructors assign."""
        nodes = [n for builder in self._builders for n in ast.walk(builder)]
        stored = [n for n in nodes if isinstance(n, ast.Attribute)]
        return self._declared | {n.attr for n in stored if _changes(n)}

    def _keeps_state(self) -> bool:
        """Return whether a method other than a constructor changes a field."""
        return any(_changes(n) for m in self._methods for n in ast.walk(m))
