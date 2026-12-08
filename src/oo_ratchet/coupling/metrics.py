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
    # Module classes and their own methods: lets ``Base.run`` resolve to a method.
    classes = {
        node.name: _method_names(node)
        for node in ast.iter_child_nodes(tree)
        if isinstance(node, ast.ClassDef)
    }
    values: list[float] = []
    for node in ast.iter_child_nodes(tree):
        if not isinstance(node, ast.ClassDef) or _is_exempt(node, stateless_values):
            continue
        lcom = _class_lcom(node, classes)
        if lcom is not None:
            values.append(lcom)
    return values


def _method_names(cls_node: ast.ClassDef) -> set[str]:
    """Return the names of the functions the class body defines."""
    return {
        item.name
        for item in cls_node.body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _class_lcom(cls_node: ast.ClassDef, classes: dict[str, set[str]]) -> float | None:
    """Return the class's LCOM, or ``None`` when it has < 2 instance methods."""
    methods = _instance_method_attrs(cls_node, classes)
    if len(methods) <= 1:
        return None
    return _lcom_from(methods)


def _instance_method_attrs(
    cls_node: ast.ClassDef, classes: dict[str, set[str]]
) -> list[set[str]]:
    """Return the ``self`` fields each instance method of the class uses."""
    defs = [
        item
        for item in ast.iter_child_nodes(cls_node)
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    stored = _stored_fields(cls_node, defs, classes)
    return [
        _method_self_attrs(item, stored)
        for item in defs
        if not is_static_or_class(item)
    ]


def _stored_fields(
    cls_node: ast.ClassDef,
    defs: list[ast.FunctionDef | ast.AsyncFunctionDef],
    classes: dict[str, set[str]],
) -> set[str]:
    """Return the attributes the class stores: data, never a method.

    A name assigned on ``self`` in any method, annotated or assigned in the
    class body, or listed in the effective ``__slots__``; a name the class
    defines as a method is not stored data, whatever else assigns it.
    """
    names = {name for item in defs for name in _own_stores(item)}
    methods = {item.name for item in defs}
    fields, slots = _class_body_fields(cls_node.body, methods, classes)
    return (names | fields | slots) - methods


_METHOD_WRAPPERS = frozenset(
    {"staticmethod", "classmethod", "property", "cached_property", "partialmethod"}
)
"""Wrappers whose result, bound in the class body, is a method, not data."""

_CALLABLE_OBJECT_FACTORIES = frozenset({"partial"})
"""Factories whose result is a callable object, not a descriptor: data, not a method."""


def _class_body_fields(
    body: list[ast.stmt], methods: set[str], classes: dict[str, set[str]]
) -> tuple[set[str], set[str]]:
    """Return the data names and the ``__slots__`` names the class body leaves bound.

    Bindings are applied in source order, so a later binding replaces an
    earlier one: a name rebound to a method stops being data.
    """
    fields: set[str] = set()
    slots: set[str] = set()
    known = set(methods)  # names bound to a method of the class, aliases included
    for name, value, deleted in _class_body_bindings(body):
        if deleted:
            fields.discard(name)
            known.discard(name)
            if name == "__slots__":
                slots = set()
        elif name == "__slots__":
            slots = _slot_names(value) if value is not None else set()
            fields.add(name)
        elif value is not None and _is_method_value(value, known, classes):
            known.add(name)
            fields.discard(name)
        else:
            known.discard(name)
            fields.add(name)
    return fields, slots


def _class_body_bindings(
    body: list[ast.stmt],
) -> list[tuple[str, ast.expr | None, bool]]:
    """Return ``(name, value, deleted)`` for each class-body binding, in order.

    ``value`` is ``None`` when the bound value is not statically known, which
    makes the name data. A bare annotation (``x: T``) binds nothing.
    """
    events: list[tuple[str, ast.expr | None, bool]] = []
    for item in body:
        if isinstance(item, ast.Delete):
            events += [
                (name, None, True)
                for target in item.targets
                for name in _target_names(target)
            ]
        elif isinstance(item, ast.Assign):
            for target in item.targets:
                events += _bind_events(target, item.value)
        elif isinstance(item, ast.AnnAssign) and item.value is not None:
            events += _bind_events(item.target, item.value)
    return events


def _bind_events(
    target: ast.expr, value: ast.expr | None
) -> list[tuple[str, ast.expr | None, bool]]:
    """Return the bindings one assignment target makes of ``value``."""
    if isinstance(target, ast.Name):
        return [(target.id, value, False)]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [
            event
            for elt, elt_value in _unpacked_pairs(target, value)
            for event in _bind_events(elt, elt_value)
        ]
    if isinstance(target, ast.Starred):
        return _bind_events(target.value, None)
    return []


def _unpacked_pairs(
    target: ast.Tuple | ast.List, value: ast.expr | None
) -> list[tuple[ast.expr, ast.expr | None]]:
    """Pair each unpacking target with its value when the unpacking is static."""
    if (
        isinstance(value, (ast.Tuple, ast.List))
        and len(value.elts) == len(target.elts)
        and not any(isinstance(e, ast.Starred) for e in [*target.elts, *value.elts])
    ):
        return list(zip(target.elts, value.elts))
    return [(elt, None) for elt in target.elts]


def _target_names(target: ast.expr) -> list[str]:
    """Return the plain names a deletion or assignment target names."""
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [name for elt in target.elts for name in _target_names(elt)]
    if isinstance(target, ast.Starred):
        return _target_names(target.value)
    return []


def _is_method_value(
    value: ast.expr, methods: set[str], classes: dict[str, set[str]]
) -> bool:
    """Return whether ``value`` names, wraps or builds a method of the class.

    ``methods`` are the class's methods and aliases bound to them; ``classes``
    maps each module-level class to its methods, for ``Base.run`` references.
    A callable-object factory (``functools.partial``) builds data, not a method.
    An unknown factory given a method is taken as a method binding.
    """
    if isinstance(value, ast.Name):
        return value.id in methods
    if isinstance(value, ast.Attribute):
        return isinstance(value.value, ast.Name) and value.attr in classes.get(
            value.value.id, set()
        )
    if not isinstance(value, ast.Call):
        return False
    func = value.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    if name in _CALLABLE_OBJECT_FACTORIES:
        return False
    wrapped = any(isinstance(a, ast.Name) and a.id in methods for a in value.args)
    nested = isinstance(func, ast.Call) and _is_method_value(func, methods, classes)
    return name in _METHOD_WRAPPERS or wrapped or nested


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


def _rebinds_self(node: ast.AST) -> bool:
    """Return whether ``node`` opens a scope whose ``self`` is not the method's.

    A nested class has its own ``self``, and so does a function or lambda that
    takes a parameter named ``self``. A closure without one shares the method's.
    """
    if isinstance(node, ast.ClassDef):
        return True
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        args = node.args
        params = [
            *args.posonlyargs,
            *args.args,
            *args.kwonlyargs,
            args.vararg,
            args.kwarg,
        ]
        return any(p is not None and p.arg == "self" for p in params)
    return False


def _scope_children(node: ast.AST) -> list[ast.AST]:
    """Return the children of ``node`` that run with the method's ``self``.

    A bare annotation (``self.x: T``) executes nothing, so only its annotation
    is searched.
    """
    if isinstance(node, ast.AnnAssign) and node.value is None:
        return [node.annotation]
    return [child for child in ast.iter_child_nodes(node) if not _rebinds_self(child)]


def _scoped_nodes(method: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.AST]:
    """Return the nodes of ``method`` that run with its own ``self``."""
    out: list[ast.AST] = []
    pending: list[ast.AST] = [method]
    while pending:
        node = pending.pop()
        out.append(node)
        pending.extend(_scope_children(node))
    return out


def _own_stores(method: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Return the names ``method`` assigns on its own ``self``.

    Closures share the method's ``self``; a nested class or a function with its
    own ``self`` parameter does not, so its body is not searched.
    """
    stores: set[str] = set()
    for node in _scoped_nodes(method):
        name = _self_store_name(node) or _indirect_store_name(node)
        if name is not None:
            stores.add(name)
    return stores


def _self_store_name(node: ast.AST) -> str | None:
    """Return X when ``node`` is a store to ``self.X``, else ``None``."""
    if not isinstance(node, ast.Attribute) or not isinstance(node.ctx, ast.Store):
        return None
    return node.attr if _is_self(node.value) else None


def _indirect_store_name(node: ast.AST) -> str | None:
    """Return X for a literal-name write of ``self.X`` made without an attribute.

    Covers ``setattr(self, "X", v)``, ``__setattr__`` called on ``self``,
    ``super()``, ``object`` or ``type(...)``, and ``self.__dict__["X"] = v``.
    A computed name is not a literal and is not counted.
    """
    if isinstance(node, ast.Subscript):
        owner = node.value
        if (
            isinstance(node.ctx, ast.Store)
            and isinstance(owner, ast.Attribute)
            and owner.attr == "__dict__"
            and _is_self(owner.value)
        ):
            return _str_const(node.slice)
        return None
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if isinstance(func, ast.Name):
        return _self_named_arg(node.args) if func.id == "setattr" else None
    if not isinstance(func, ast.Attribute) or func.attr != "__setattr__":
        return None
    receiver = func.value
    if _is_self(receiver) or _is_call_named(receiver, "super"):
        return _str_const(node.args[0]) if node.args else None
    is_object = isinstance(receiver, ast.Name) and receiver.id == "object"
    if is_object or _is_call_named(receiver, "type"):
        return _self_named_arg(node.args)
    return None


def _self_named_arg(args: list[ast.expr]) -> str | None:
    """Return the literal name in an unbound ``(self, "X", ...)`` argument list."""
    if len(args) >= 2 and _is_self(args[0]):
        return _str_const(args[1])
    return None


def _is_self(node: ast.expr) -> bool:
    return isinstance(node, ast.Name) and node.id == "self"


def _is_call_named(node: ast.expr, name: str) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == name
    )


def _str_const(node: ast.expr) -> str | None:
    """Return the value of a string literal, else ``None``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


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
    # which is a use of that field. Nested classes and functions that bind
    # their own ``self`` are not part of the method's scope.
    nodes = _scoped_nodes(method)
    call_targets = {node.func for node in nodes if isinstance(node, ast.Call)}
    return {
        node.attr
        for node in nodes
        if _is_self_attr(node) and (node not in call_targets or node.attr in stored)
    }


def _is_self_attr(node: ast.AST) -> bool:
    """Return whether ``node`` is a ``self.<name>`` attribute."""
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
    )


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
