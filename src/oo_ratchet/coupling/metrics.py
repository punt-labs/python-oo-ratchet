"""Coupling and cohesion metrics for a single parsed Python module."""

from __future__ import annotations

import ast
from itertools import combinations

from oo_ratchet.core.domain.astnames import Method, is_static_or_class

from .bundles import FieldBundles
from .class_body import ClassBody, bare_names
from .class_state import ClassState
from .imports import ImportResolver
from .receivers import own_nodes, self_field

_TYPE_BASES = frozenset({"Protocol", "TypedDict", "BaseModel"})


def module_coupling_metrics(
    tree: ast.Module, resolver: ImportResolver, stateless_values: str = "dataclass"
) -> dict[str, float | int]:
    """Compute one module's efferent coupling, interface width, and LCOM.

    Return every per-module metric of the parsed module ``tree`` as a
    JSON-serializable dict. The caller names the row: the module's path is not
    part of its scores. ``resolver`` finds its internal imports.
    ``stateless_values`` ("any" or "dataclass") picks which stateless classes
    the interface width exempts.

    ``circular_imports`` is left at 0 here and filled in by the scorer once the
    whole-package import graph is known -- a single module cannot see a cycle it
    only participates in.
    """
    lcom_values = _lcom_values(tree, stateless_values)
    return {
        "efferent_coupling": len(resolver.internal_imports(tree)),
        "public_names": _public_names(tree),
        "circular_imports": 0,  # filled by the scorer after graph analysis
        "max_lcom": max(lcom_values) if lcom_values else 0.0,
        "avg_lcom": (
            round(sum(lcom_values) / len(lcom_values), 3) if lcom_values else 0.0
        ),
    }


# ---- public interface width ----


def _public_names(tree: ast.Module) -> int:
    """Return the module's public name count: ``__all__`` when declared."""
    explicit = _all_count(tree)
    return explicit if explicit is not None else _heuristic_count(tree)


def _all_count(tree: ast.Module) -> int | None:
    """Return ``len(__all__)`` if the module declares it, else ``None``."""
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        listed = node.value
        if "__all__" in bare_names(node.targets) and isinstance(
            listed, (ast.List, ast.Tuple)
        ):
            return len(listed.elts)
    return None


def _heuristic_count(tree: ast.Module) -> int:
    """Return the count of top-level names that do not start with ``_``."""
    names = (name for node in tree.body for name in _bound_names(node))
    return sum(not name.startswith("_") for name in names)


def _bound_names(node: ast.stmt) -> list[str]:
    """Return the names a top-level definition or plain assignment binds."""
    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        return [node.name]
    return bare_names(node.targets) if isinstance(node, ast.Assign) else []


# ---- LCOM cohesion ----


def _lcom_values(tree: ast.Module, stateless_values: str) -> list[float]:
    """Return the LCOM of every top-level class LCOM can measure."""
    values: list[float] = []
    bundles = FieldBundles(tree)
    for node in ast.iter_child_nodes(tree):
        if not isinstance(node, ast.ClassDef) or _is_exempt(node, stateless_values):
            continue
        lcom = _class_lcom(node, bundles)
        if lcom is not None:
            values.append(lcom)
    return values


def _class_lcom(cls_node: ast.ClassDef, bundles: FieldBundles) -> float | None:
    """Return the class's LCOM, or ``None`` when it has < 2 instance methods."""
    methods = _instance_method_attrs(cls_node, bundles)
    if len(methods) <= 1:
        return None
    return _lcom_from(methods)


def _instance_method_attrs(
    cls_node: ast.ClassDef, bundles: FieldBundles
) -> list[set[str]]:
    """Return the ``self`` fields each instance method of the class uses.

    A method uses the fields it names and the fields of every method of the
    same class it reaches through ``self.<method>``, however many calls deep.
    A public method that works only through private helpers shares their data.
    A field that holds a bundle of the module (``bundles``) is read as the
    bundle's fields.
    """
    body = ClassBody(cls_node)
    defs = body.defs
    stored = body.stored_fields()
    held = bundles.held_by(cls_node, defs)
    own = [_method_self_attrs(item, stored, bundles.uses(item, held)) for item in defs]
    targets = _reach_targets(defs)
    uses = [_sibling_uses(item, targets, stored) for item in defs]
    return [
        _reached_fields(index, own, uses)
        for index, item in enumerate(defs)
        if not is_static_or_class(item)
    ]


_Targets = dict[tuple[str, str], int]
"""The instance method a ``self.X`` access runs: (name, accessor) to its position."""

_ACCESSOR: dict[type[ast.expr_context], str] = {ast.Store: "setter", ast.Del: "deleter"}
"""The property accessor a ``self.X`` store or delete runs; a read runs the getter."""


def _reach_targets(defs: list[Method]) -> _Targets:
    """Return the instance methods of the class by (name, accessor); the last wins.

    A static or class method is left out: its fields, if it names any, belong
    to an object it builds, not to its caller.
    """
    return {
        (item.name, _accessor(item)): index
        for index, item in enumerate(defs)
        if not is_static_or_class(item)
    }


def _sibling_uses(method: Method, targets: _Targets, stored: set[str]) -> set[int]:
    """Return the positions of the methods ``method`` reaches through ``self.X``.

    A read or call runs the plain method or property getter, a store
    ``@X.setter``, a ``del`` ``@X.deleter``, and ``self.X += 1`` the getter and
    the setter. A name the class stores as data reaches none, and neither does
    an access under a nested class, function or lambda with its own ``self``.
    """
    reached: set[int] = set()
    for node in own_nodes(method):
        for key in _access_keys(node, stored):
            if key in targets:
                reached.add(targets[key])
    return reached


def _access_keys(node: ast.AST, stored: set[str]) -> list[tuple[str, str]]:
    """Return the (name, accessor) pairs ``node`` runs on ``self``, if any."""
    if isinstance(node, ast.AugAssign):
        name, accessor = self_field(node.target), ""
    elif isinstance(node, ast.Attribute):
        name, accessor = self_field(node), _ACCESSOR.get(type(node.ctx), "")
    else:
        return []
    return [(name, accessor)] if name and name not in stored else []


def _accessor(method: Method) -> str:
    """Return "setter" or "deleter" for such a property accessor, else ""."""
    kinds = {d.attr for d in method.decorator_list if isinstance(d, ast.Attribute)}
    kinds &= {"setter", "deleter"}
    return min(kinds) if kinds else ""


def _reached_fields(start: int, own: list[set[str]], uses: list[set[int]]) -> set[str]:
    """Return the fields of method ``start`` and of every sibling it reaches."""
    fields: set[str] = set()
    seen: set[int] = set()
    pending = [start]
    while pending:
        index = pending.pop()
        if index in seen:
            continue
        seen.add(index)
        fields |= own[index]
        pending.extend(uses[index])
    return fields


def _method_self_attrs(
    method: ast.FunctionDef | ast.AsyncFunctionDef,
    stored: set[str],
    bundled: dict[int, set[str]],
) -> set[str]:
    """Return the ``self`` fields ``method`` reads, writes or calls through.

    ``bundled`` gives, by node id, the bundle fields an access of a field that
    holds a bundle uses; they stand in for the field's own name.
    """
    # LCOM measures DATA cohesion -- fields shared between methods. Count
    # every ``self.<name>`` field read/write, public or private (an
    # underscore-only filter under-reads frozen dataclass value objects
    # whose fields are public by contract, PY-CC-6). A call ``self.X()`` is
    # method dispatch, not shared state -- whether X is defined here or
    # inherited -- unless X is a field the class stores (an injected callable),
    # which is a use of that field.
    call_targets = {
        node.func for node in ast.walk(method) if isinstance(node, ast.Call)
    }
    used = [
        node
        for node in _self_attributes(method)
        if node not in call_targets or node.attr in stored
    ]
    return set[str]().union(*(bundled.get(id(node), {node.attr}) for node in used))


def _self_attributes(
    method: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[ast.Attribute]:
    """Return every ``self.<name>`` attribute node inside ``method``."""
    return [
        node
        for node in ast.walk(method)
        if isinstance(node, ast.Attribute) and self_field(node)
    ]


def _lcom_from(methods: list[set[str]]) -> float:
    """Return the share of method pairs that use no field in common."""
    total = 0
    disjoint = 0
    for m1, m2 in combinations(methods, 2):
        total += 1
        if not m1 & m2:
            disjoint += 1
    return round(disjoint / total, 3) if total else 0.0


def _is_exempt(node: ast.ClassDef, stateless_values: str) -> bool:
    """Return True for data shapes and stateless values, which LCOM cannot see.

    The default exempts value shapes that store no instance state;
    ``stateless_values == "any"`` also exempts every class that stores no
    private ``self._*`` state, so it is a superset of the default.
    """
    if _is_type_definition(node):
        return True
    if _declares_value_shape(node) and ClassState(node).stores_nothing():
        return True
    return stateless_values == "any" and ClassState(node).stores_none()


def _declares_value_shape(node: ast.ClassDef) -> bool:
    """Return True for a ``@dataclass`` or an empty-``__slots__`` marker class."""
    return any(map(_is_dataclass, node.decorator_list)) or any(
        map(_is_empty_slots, node.body)
    )


def _is_dataclass(deco: ast.expr) -> bool:
    """Return whether the decorator ``deco`` is ``dataclass``, called or not."""
    target = deco.func if isinstance(deco, ast.Call) else deco
    if isinstance(target, ast.Name):
        return target.id == "dataclass"
    return isinstance(target, ast.Attribute) and target.attr == "dataclass"


def _is_empty_slots(item: ast.stmt) -> bool:
    """Return whether ``item`` declares ``__slots__ = ()``."""
    return (
        isinstance(item, ast.Assign)
        and "__slots__" in bare_names(item.targets)
        and isinstance(item.value, ast.Tuple)
        and not item.value.elts
    )


def _is_type_definition(node: ast.ClassDef) -> bool:
    """Return True for Protocol/TypedDict/BaseModel classes (excluded from LCOM)."""
    for base in node.bases:
        target = base.value if isinstance(base, ast.Subscript) else base
        if isinstance(target, ast.Name) and target.id in _TYPE_BASES:
            return True
    return False
