"""The private fields-only classes of a module, read as the fields they hold."""

from __future__ import annotations

import ast
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_classvar

_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_NESTED = (*_DEFS, ast.ClassDef)


class FieldBundles:
    """The bundles of one module: top-level private classes of fields only.

    A bundle has a private name, no base, no method and at least one annotated
    field. A class that keeps one in a field keeps the bundle's fields under
    another name, so cohesion reads ``self._b.x`` as a use of the field ``x``
    of ``_b``, not of ``_b`` whole. The score is then the same whether the
    fields sit on the class or in the bundle.
    """

    _fields: dict[str, tuple[str, ...]]

    def __new__(cls, tree: ast.Module) -> Self:
        """Find the bundles among the top-level classes of ``tree``."""
        self = super().__new__(cls)
        found = {
            node.name: _field_names(node)
            for node in tree.body
            if isinstance(node, ast.ClassDef)
        }
        self._fields = {name: fields for name, fields in found.items() if fields}
        return self

    def held_by(self, holder: ast.ClassDef) -> dict[str, tuple[str, ...]]:
        """Return the fields of ``holder`` that hold a bundle, with its fields.

        A field holds a bundle when the class body annotates it with the
        bundle's name, or a method assigns a call of the bundle to it. A
        local variable of a method is no field.
        """
        declared = [pair for item in holder.body for pair in _annotated(item)]
        methods = [item for item in holder.body if isinstance(item, _DEFS)]
        built = [
            pair for item in methods for node in ast.walk(item) for pair in _built(node)
        ]
        return {
            field: self._fields[bundle]
            for field, bundle in [*declared, *built]
            if bundle in self._fields
        }

    @staticmethod
    def uses(method: Method, held: dict[str, tuple[str, ...]]) -> dict[int, set[str]]:
        """Return, by node id, the bundle fields each ``self.F`` of ``method`` uses.

        ``self.F.x`` uses the one field ``F.x``. Any other ``self.F`` hands the
        bundle on whole and uses every field of it.
        """
        if not held:
            return {}
        one = {
            id(node.value): node.attr
            for node in ast.walk(method)
            if isinstance(node, ast.Attribute)
        }
        fields = ((node, _self_field(node)) for node in ast.walk(method))
        return {
            id(node): _used(name, held[name], one.get(id(node), ""))
            for node, name in fields
            if name in held
        }


def _used(field: str, fields: tuple[str, ...], attr: str) -> set[str]:
    """Return the names of the bundle fields one access of ``field`` uses."""
    names = (attr,) if attr in fields else fields
    return {f"{field}.{name}" for name in names}


def _field_names(node: ast.ClassDef) -> tuple[str, ...]:
    """Return the field names of a private fields-only class, else none."""
    if not _is_fields_only(node):
        return ()
    return tuple(name for item in node.body for name in _fields_of(item))


def _is_fields_only(node: ast.ClassDef) -> bool:
    """Return whether ``node`` has a private name, no base, method or class."""
    private = node.name.startswith("_") and not node.name.startswith("__")
    plain = not node.bases and not any(isinstance(n, _NESTED) for n in node.body)
    return private and plain


def _fields_of(item: ast.stmt) -> list[str]:
    """Return the fields a class-body statement declares: ``x: T`` or ``x = v``."""
    targets: list[ast.expr] = []
    if isinstance(item, ast.AnnAssign) and not is_classvar(item.annotation):
        targets = [item.target]
    if isinstance(item, ast.Assign):
        targets = item.targets
    names = (t.id for t in targets if isinstance(t, ast.Name))
    return [name for name in names if not name.startswith("__")]


def _annotated(item: ast.stmt) -> list[tuple[str, str]]:
    """Return the (field, class name) pair of a class-body ``F: B``, if any."""
    if not isinstance(item, ast.AnnAssign):
        return []
    target, bundle = item.target, item.annotation
    if isinstance(target, ast.Name) and isinstance(bundle, ast.Name):
        return [(target.id, bundle.id)]
    return []


def _built(node: ast.AST) -> list[tuple[str, str]]:
    """Return the (field, class name) pairs of a ``self.F = B(...)`` store.

    The annotated form ``self.F: B = B(...)`` counts too.
    """
    targets: list[ast.expr] = []
    if isinstance(node, ast.Assign):
        targets = node.targets
    if isinstance(node, ast.AnnAssign):
        targets = [node.target]
    value = getattr(node, "value", None)
    func = value.func if isinstance(value, ast.Call) else None
    if not isinstance(func, ast.Name):
        return []
    fields = (_self_field(target) for target in targets)
    return [(field, func.id) for field in fields if field]


def _self_field(node: ast.AST) -> str:
    """Return X when ``node`` is ``self.X``, else ""."""
    if not isinstance(node, ast.Attribute):
        return ""
    owner = node.value
    return node.attr if isinstance(owner, ast.Name) and owner.id == "self" else ""
