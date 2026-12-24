"""The private fields-only classes of a module, read as the fields they hold."""

from __future__ import annotations

import ast
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_classvar

_NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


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
        bundle's name, or a method assigns a call of the bundle to it.
        """
        held: dict[str, tuple[str, ...]] = {}
        for node in ast.walk(holder):
            for field, bundle in _holdings(node):
                if bundle in self._fields:
                    held[field] = self._fields[bundle]
        return held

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
    fields = (_field(item) for item in node.body)
    return tuple(name for name in fields if name)


def _is_fields_only(node: ast.ClassDef) -> bool:
    """Return whether ``node`` has a private name, no base, method or class."""
    private = node.name.startswith("_") and not node.name.startswith("__")
    plain = not node.bases and not any(isinstance(n, _NESTED) for n in node.body)
    return private and plain


def _field(item: ast.stmt) -> str:
    """Return the name an annotated field statement declares, else ""."""
    if not isinstance(item, ast.AnnAssign) or is_classvar(item.annotation):
        return ""
    return item.target.id if isinstance(item.target, ast.Name) else ""


def _holdings(node: ast.AST) -> list[tuple[str, str]]:
    """Return the (field, class name) pairs of ``F: B`` or ``self.F = B()``."""
    if isinstance(node, ast.AnnAssign):
        return _annotated(node)
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return _built(node.targets, node.value.func)
    return []


def _annotated(node: ast.AnnAssign) -> list[tuple[str, str]]:
    """Return the pair of a class-body ``F: B``, if that is what ``node`` is."""
    target, bundle = node.target, node.annotation
    if isinstance(target, ast.Name) and isinstance(bundle, ast.Name):
        return [(target.id, bundle.id)]
    return []


def _built(targets: list[ast.expr], func: ast.expr) -> list[tuple[str, str]]:
    """Return the pairs of ``self.F = B(...)`` for a call of the name ``func``."""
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
