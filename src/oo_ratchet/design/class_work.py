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

from .field_changes import changes_a_field

__all__ = ["ClassWork"]


def _assigned(builder: Method) -> set[str]:
    """Return the attributes ``builder`` assigns on ``self`` or the new object."""
    stored = [n for n in ast.walk(builder) if isinstance(n, ast.Attribute)]
    named = [n for n in stored if isinstance(n.value, ast.Name)]
    return {n.attr for n in named if isinstance(n.ctx, ast.Store)}


def _slots(node: ast.ClassDef) -> set[str]:
    """Return the names a literal ``__slots__`` of ``node`` lists."""
    assigns = [n for n in node.body if isinstance(n, ast.Assign)]
    slots = [n.value for n in assigns if "__slots__" in ast.unparse(n.targets[0])]
    names: set[str] = set()
    return names.union(*map(_strings, slots))


def _strings(value: ast.expr) -> set[str]:
    """Return the string constants in ``value``."""
    constants = [c for c in ast.walk(value) if isinstance(c, ast.Constant)]
    return {c.value for c in constants if isinstance(c.value, str)}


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
        self._declared = _declared(node) | _slots(node)
        return self

    def entry(self) -> Method | None:
        """Return the one public instance method, when every other is private.

        None when the class has a special method, no public method or several,
        or when the public one is a property, a static or a class method.
        """
        public = [m for m in self._methods if not m.name.startswith("_")]
        if len(public) != 1 or self._has_special():
            return None
        only = public[0]
        return None if is_property(only) or is_static_or_class(only) else only

    def _has_special(self) -> bool:
        """Return whether a method besides the constructors is a special one."""
        return any(m.name.startswith("__") for m in self._methods)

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
        return self._declared.union(*map(_assigned, self._builders))

    def _keeps_state(self) -> bool:
        """Return whether a method other than a constructor changes a field."""
        return any(map(changes_a_field, self._methods))
