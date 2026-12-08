"""Coupling and cohesion metrics for a single parsed Python module."""

from __future__ import annotations

import ast
from itertools import combinations
from typing import Self

from oo_ratchet.core.domain.astnames import is_static_or_class

from .class_state import ClassState
from .imports import ImportResolver

_TYPE_BASES = frozenset({"Protocol", "TypedDict", "BaseModel"})


class ModuleCouplingMetrics:
    """Compute one module's efferent coupling, interface width, and LCOM.

    ``circular_imports`` is left at 0 here and filled in by the scorer once the
    whole-package import graph is known -- a single module cannot see a cycle it
    only participates in.
    """

    _path: str
    _tree: ast.Module
    _resolver: ImportResolver
    _stateless_values: str

    def __new__(
        cls,
        path: str,
        tree: ast.Module,
        resolver: ImportResolver,
        stateless_values: str = "dataclass",
    ) -> Self:
        """Bind the parsed module ``tree`` stored at ``path``.

        ``resolver`` finds its internal imports. ``stateless_values`` ("any" or
        "dataclass") picks which stateless classes the interface width exempts.
        """
        self = super().__new__(cls)
        self._path = path
        self._tree = tree
        self._resolver = resolver
        self._stateless_values = stateless_values
        return self

    def compute(self) -> dict[str, float | int | str]:
        """Return every per-module metric as a JSON-serializable dict."""
        lcom_values = _lcom_values(self._tree, self._stateless_values)
        return {
            "file": self._path,
            "efferent_coupling": len(self._resolver.internal_imports(self._tree)),
            "public_names": _public_names(self._tree),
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
    for node in ast.iter_child_nodes(tree):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (
                isinstance(target, ast.Name)
                and target.id == "__all__"
                and isinstance(node.value, (ast.List, ast.Tuple))
            ):
                return len(node.value.elts)
    return None


def _heuristic_count(tree: ast.Module) -> int:
    """Return the count of top-level names that do not start with ``_``."""
    return sum(_node_public_names(node) for node in ast.iter_child_nodes(tree))


def _node_public_names(node: ast.AST) -> int:
    """Return how many public names one top-level statement binds."""
    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        return 0 if node.name.startswith("_") else 1
    if isinstance(node, ast.Assign):
        return sum(
            1
            for t in node.targets
            if isinstance(t, ast.Name) and not t.id.startswith("_")
        )
    return 0


# ---- LCOM cohesion ----


def _lcom_values(tree: ast.Module, stateless_values: str) -> list[float]:
    """Return the LCOM of every top-level class LCOM can measure."""
    values: list[float] = []
    for node in ast.iter_child_nodes(tree):
        if not isinstance(node, ast.ClassDef) or _is_exempt(node, stateless_values):
            continue
        lcom = _class_lcom(node)
        if lcom is not None:
            values.append(lcom)
    return values


def _class_lcom(cls_node: ast.ClassDef) -> float | None:
    """Return the class's LCOM, or ``None`` when it has < 2 instance methods."""
    methods = _instance_method_attrs(cls_node)
    if len(methods) <= 1:
        return None
    return _lcom_from(methods)


def _instance_method_attrs(cls_node: ast.ClassDef) -> list[set[str]]:
    """Return the ``self`` fields each instance method of the class uses."""
    defs = [
        item
        for item in ast.iter_child_nodes(cls_node)
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    stored = _stored_fields(cls_node, defs)
    return [
        _method_self_attrs(item, stored)
        for item in defs
        if not is_static_or_class(item)
    ]


def _stored_fields(
    cls_node: ast.ClassDef, defs: list[ast.FunctionDef | ast.AsyncFunctionDef]
) -> set[str]:
    """Return the attributes the class stores: data, never a method.

    A name assigned on ``self`` in any method, annotated or assigned in the
    class body, or listed in ``__slots__``; a name the class defines as a
    method is not stored data, whatever else assigns it.
    """
    names = {name for item in defs for name in _own_stores(item)}
    methods = {item.name for item in defs}
    body: set[str] = set()
    for item in cls_node.body:
        if isinstance(item, ast.Delete):
            body -= {t.id for t in item.targets if isinstance(t, ast.Name)}
        elif not _binds_a_method(item, methods):
            body |= _body_fields(item)
    return (names | body) - methods


_METHOD_WRAPPERS = frozenset(
    {"staticmethod", "classmethod", "property", "cached_property", "partialmethod"}
)
"""Wrappers whose result, bound in the class body, is a method, not data."""


def _binds_a_method(item: ast.AST, methods: set[str]) -> bool:
    """Return whether a class-body assignment binds a method, not data.

    ``execute = run`` aliases a method of the class; a call that wraps one
    (``partialmethod(f, 1)``, ``singledispatchmethod(f)``, a decorator factory
    ``lru_cache(maxsize=None)(f)``) or a known method wrapper
    (``staticmethod(...)``, ``property(...)``) builds one. Calling either is
    dispatch.
    """
    value = item.value if isinstance(item, (ast.Assign, ast.AnnAssign)) else None
    return value is not None and _is_method_value(value, methods)


def _is_method_value(value: ast.expr, methods: set[str]) -> bool:
    """Return whether ``value`` names, wraps or builds a method of the class."""
    if isinstance(value, ast.Name):
        return value.id in methods
    if not isinstance(value, ast.Call):
        return False
    func = value.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    wrapped = any(isinstance(a, ast.Name) and a.id in methods for a in value.args)
    nested = isinstance(func, ast.Call) and _is_method_value(func, methods)
    return name in _METHOD_WRAPPERS or wrapped or nested


def _body_fields(item: ast.AST) -> set[str]:
    """Return the field names one class-body statement binds.

    A bare annotation (``x: T`` with no value) binds nothing by itself: an
    instance store or a value makes the name data.
    """
    if isinstance(item, ast.AnnAssign) and item.value is not None:
        targets: list[ast.expr] = [item.target]
    elif isinstance(item, ast.Assign):
        targets = list(item.targets)
    else:
        return set()
    names = {t.id for t in targets if isinstance(t, ast.Name)}
    value = item.value
    if "__slots__" in names and value is not None:
        return names | _slot_names(value)
    return names


def _slot_names(value: ast.expr) -> set[str]:
    """Return the names a ``__slots__`` value lists: a string, sequence or dict."""
    if isinstance(value, ast.Dict):
        elts: list[ast.expr | None] = list(value.keys)
    elif isinstance(value, (ast.Tuple, ast.List, ast.Set)):
        elts = list(value.elts)
    else:
        elts = [value]
    return {
        e.value
        for e in elts
        if isinstance(e, ast.Constant) and isinstance(e.value, str)
    }


def _own_stores(method: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Return the names ``method`` assigns on its own ``self``.

    Nested functions and lambdas share the method's ``self``; a nested class
    has its own, so its body is not searched.
    """
    stores: set[str] = set()
    pending: list[ast.AST] = list(ast.iter_child_nodes(method))
    while pending:
        node = pending.pop()
        if isinstance(node, ast.ClassDef):
            continue
        name = _self_store_name(node)
        if name is not None:
            stores.add(name)
        pending.extend(ast.iter_child_nodes(node))
    return stores


def _self_store_name(node: ast.AST) -> str | None:
    """Return X when ``node`` is a store to ``self.X``, else ``None``."""
    if not isinstance(node, ast.Attribute) or not isinstance(node.ctx, ast.Store):
        return None
    owner = node.value
    return node.attr if isinstance(owner, ast.Name) and owner.id == "self" else None


def _method_self_attrs(
    method: ast.FunctionDef | ast.AsyncFunctionDef, stored: set[str]
) -> set[str]:
    """Return the ``self`` fields ``method`` reads, writes or calls through."""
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
    return {
        node.attr
        for node in _self_attributes(method)
        if node not in call_targets or node.attr in stored
    }


def _self_attributes(
    method: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[ast.Attribute]:
    """Return every ``self.<name>`` attribute node inside ``method``."""
    return [
        node
        for node in ast.walk(method)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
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
        and any(isinstance(t, ast.Name) and t.id == "__slots__" for t in item.targets)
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
