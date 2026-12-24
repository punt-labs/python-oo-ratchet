"""Coupling and cohesion metrics for a single parsed Python module."""

from __future__ import annotations

import ast
from itertools import combinations
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_static_or_class

from .bundles import FieldBundles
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
    defs = [
        item
        for item in ast.iter_child_nodes(cls_node)
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    stored = _stored_fields(cls_node, defs)
    held = bundles.held_by(cls_node)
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
    pending: list[ast.AST] = list(ast.iter_child_nodes(method))
    while pending:
        node = pending.pop()
        if _other_receiver(node):
            continue
        pending.extend(ast.iter_child_nodes(node))
        for key in _access_keys(node, stored):
            if key in targets:
                reached.add(targets[key])
    return reached


def _access_keys(node: ast.AST, stored: set[str]) -> list[tuple[str, str]]:
    """Return the (name, accessor) pairs ``node`` runs on ``self``, if any."""
    if isinstance(node, ast.AugAssign):
        name = _self_attr_name(node.target, stored)
        return [(name, "")] if name else []
    name = _self_attr_name(node, stored)
    if not name or not isinstance(node, ast.Attribute):
        return []
    return [(name, _ACCESSOR.get(type(node.ctx), ""))]


def _self_attr_name(node: ast.AST, stored: set[str]) -> str:
    """Return X when ``node`` is ``self.X`` and X is not stored data, else ""."""
    if not isinstance(node, ast.Attribute) or node.attr in stored:
        return ""
    owner = node.value
    return node.attr if isinstance(owner, ast.Name) and owner.id == "self" else ""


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


def _stored_fields(
    cls_node: ast.ClassDef, defs: list[ast.FunctionDef | ast.AsyncFunctionDef]
) -> set[str]:
    """Return the attributes the class stores: data, never a method.

    A name assigned on ``self`` in any method, or bound to data by the class
    body (read in order, ``__slots__`` included); a name that ends up bound to
    a method -- a ``def``, an alias of one, or a wrapper of one -- is not data.
    """
    stores = {name for item in defs for name in _own_stores(item)}
    data, methods = _body_bindings(cls_node, {item.name for item in defs})
    return (stores | data) - methods


_Bindings = tuple[set[str], set[str], set[str]]
"""What the class body has bound so far: (data names, method names, slots)."""


def _body_bindings(cls_node: ast.ClassDef, defs: set[str]) -> tuple[set[str], set[str]]:
    """Read the class body in order; return (data names, method names).

    A later binding replaces an earlier one, ``del`` unbinds, and the last
    ``__slots__`` binding names the slots.
    """
    bases = {b.id for b in cls_node.bases if isinstance(b, ast.Name)}
    state: _Bindings = (set(), set(defs), set())
    for item in cls_node.body:
        state = _read_binding(item, state, bases)
    data, methods, slots = state
    return data | slots, methods


def _read_binding(item: ast.AST, state: _Bindings, bases: set[str]) -> _Bindings:
    """Return the bindings after one top-level class-body statement."""
    data, methods, slots = state
    if isinstance(item, ast.Delete):
        gone = _names(item.targets)
        return data - gone, methods - gone, set() if "__slots__" in gone else slots
    names, value = _binding(item)
    if value is None:
        return state
    if "__slots__" in names:
        slots = _slot_names(value)
    if _is_method_value(value, methods, bases):
        return data - names, methods | names, slots
    return data | names, methods - names, slots


def _binding(item: ast.AST) -> tuple[set[str], ast.expr | None]:
    """Return the names a class-body statement binds and the value, if any.

    A bare annotation (``x: T`` with no value) binds nothing.
    """
    if isinstance(item, ast.AnnAssign) and item.value is not None:
        return _names([item.target]), item.value
    if isinstance(item, ast.Assign):
        return _names(item.targets), item.value
    return set(), None


def _names(targets: list[ast.expr]) -> set[str]:
    return {t.id for t in targets if isinstance(t, ast.Name)}


_METHOD_WRAPPERS = frozenset(
    {"staticmethod", "classmethod", "property", "cached_property", "partialmethod"}
)
"""Wrappers whose result, bound in the class body, is a method, not data."""


def _is_method_value(value: ast.expr, methods: set[str], bases: set[str]) -> bool:
    """Return whether ``value`` names, wraps or builds a method of the class.

    ``execute = run`` (or an alias of an alias) names one; ``Base.run`` names
    a base class's; a call taking one as an argument (``singledispatchmethod(f)``,
    ``lru_cache(maxsize=None)(f)``) or a known method wrapper builds one.
    ``functools.partial(f, ...)`` builds a plain callable object: data.
    """
    if isinstance(value, ast.Name):
        return value.id in methods
    if isinstance(value, ast.Attribute):
        return isinstance(value.value, ast.Name) and value.value.id in bases
    return isinstance(value, ast.Call) and _is_method_call(value, methods, bases)


def _is_method_call(call: ast.Call, methods: set[str], bases: set[str]) -> bool:
    """Return whether a class-body call builds a method (see ``_is_method_value``)."""
    func = call.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    if name == "partial":
        return False
    wrapped = any(isinstance(a, ast.Name) and a.id in methods for a in call.args)
    nested = isinstance(func, ast.Call) and _is_method_call(func, methods, bases)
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


def _own_stores(method: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Return the names ``method`` assigns on its own ``self``.

    A closure shares the method's ``self``; a nested class, or a nested
    function or lambda with a ``self`` parameter of its own, has another
    receiver and is not searched. A bare annotation ``self.x: T`` writes
    nothing.
    """
    stores: set[str] = set()
    pending: list[ast.AST] = list(ast.iter_child_nodes(method))
    while pending:
        node = pending.pop()
        if _other_receiver(node) or (
            isinstance(node, ast.AnnAssign) and node.value is None
        ):
            continue
        name = _self_store_name(node)
        if name is not None:
            stores.add(name)
        pending.extend(ast.iter_child_nodes(node))
    return stores


def _other_receiver(node: ast.AST) -> bool:
    """Return whether ``node`` binds its own ``self`` (a class, or a ``self`` arg)."""
    if isinstance(node, ast.ClassDef):
        return True
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        return False
    args = node.args
    return any(
        a.arg == "self" for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]
    )


def _self_store_name(node: ast.AST) -> str | None:
    """Return X when ``node`` is a store to ``self.X``, else ``None``."""
    if not isinstance(node, ast.Attribute) or not isinstance(node.ctx, ast.Store):
        return None
    owner = node.value
    return node.attr if isinstance(owner, ast.Name) and owner.id == "self" else None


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
