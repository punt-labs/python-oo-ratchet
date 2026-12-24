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


_MUTATORS = frozenset(
    {
        "add",
        "append",
        "clear",
        "discard",
        "extend",
        "insert",
        "pop",
        "popitem",
        "remove",
        "reverse",
        "setdefault",
        "sort",
        "update",
    }
)
_SETTERS = frozenset({"setattr", "delattr"})
_SELF_SETTERS = frozenset({"__setattr__", "__delattr__"})


def _state_changes(method: Method) -> bool:
    """Return whether ``method`` changes a field of ``self``.

    It does when it assigns or deletes ``self.<field>`` or an item of it,
    sets one through ``setattr``, calls a method of a field and drops the
    result (``self._seen.add(x)``), or calls one that changes its receiver
    (``self._items.pop()``). A local bound to a field, as in
    ``rows = self._rows``, counts as that field.
    """
    nodes = list(ast.walk(method))
    bound = [n for n in nodes if isinstance(n, ast.Assign) and _is_field(n.value)]
    targets = [t for n in bound for t in n.targets if isinstance(t, ast.Name)]
    held = {t.id for t in targets}
    return any(_stores(n, held) or _calls(n, held) for n in nodes)


def _stores(node: ast.AST, held: set[str]) -> bool:
    """Return whether ``node`` assigns or deletes a field or an item of one."""
    if not isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del)):
        return False
    target = node.value if isinstance(node, ast.Subscript) else node
    return _is_field(target) or (target is not node and _is_held(target, held))


def _calls(node: ast.AST, held: set[str]) -> bool:
    """Return whether ``node`` is a call that changes a field."""
    call = node.value if isinstance(node, ast.Expr) else node
    func = call.func if isinstance(call, ast.Call) else None
    if isinstance(call, ast.Call) and isinstance(func, ast.Name):
        return func.id in _SETTERS and _is_held(next(iter(call.args), None), {"self"})
    receiver = getattr(func, "value", None)
    name = getattr(func, "attr", "")
    if _is_held(receiver, {"self"}):
        return name in _SELF_SETTERS
    if not (_is_field(receiver) or _is_held(receiver, held)):
        return False
    return isinstance(node, ast.Expr) or name in _MUTATORS


def _is_held(node: object, held: set[str]) -> bool:
    """Return whether ``node`` is one of the names in ``held``."""
    return isinstance(node, ast.Name) and node.id in held


def _is_field(node: object) -> bool:
    """Return whether ``node`` is ``self.<name>``."""
    owner = node.value if isinstance(node, ast.Attribute) else None
    return isinstance(owner, ast.Name) and owner.id == "self"


def _assigned(builder: Method) -> set[str]:
    """Return the attributes ``builder`` assigns on ``self`` or the new object."""
    stored = [n for n in ast.walk(builder) if isinstance(n, ast.Attribute)]
    named = [n for n in stored if isinstance(n.value, ast.Name)]
    return {n.attr for n in named if isinstance(n.ctx, ast.Store)}


def _slots(node: ast.ClassDef) -> set[str]:
    """Return the names a literal ``__slots__`` of ``node`` lists."""
    assigns = [n for n in node.body if isinstance(n, ast.Assign)]
    slots = [n.value for n in assigns if "__slots__" in ast.unparse(n.targets[0])]
    constants = [c for value in slots for c in ast.walk(value)]
    return {c.value for c in constants if isinstance(c, ast.Constant)} - {None}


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
        return self._declared.union(*map(_assigned, self._builders))

    def _keeps_state(self) -> bool:
        """Return whether a method other than a constructor changes a field."""
        return any(map(_state_changes, self._methods))
