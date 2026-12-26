"""Coupling and cohesion metrics for a single parsed Python module."""

from __future__ import annotations

import ast
from itertools import combinations
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_static_or_class

from .bundles import FieldBundles
from .class_body import ClassBody, bare_names
from .imports import ImportResolver
from .receivers import own_nodes, self_field

_TYPE_BASES = frozenset({"Protocol", "TypedDict", "BaseModel"})
_ENUM_BASES = frozenset({"Enum", "StrEnum", "IntEnum", "Flag", "IntFlag", "ReprEnum"})
"""The standard enum bases, as a class names them (``Enum`` or ``enum.Enum``)."""

_MUTATORS = frozenset(
    {
        "add",
        "append",
        "appendleft",
        "clear",
        "discard",
        "extend",
        "insert",
        "pop",
        "popitem",
        "remove",
        "setdefault",
        "sort",
        "update",
    }
)
"""Methods that change the list, set or dict they are called on, in place."""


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
    if _declares_value_shape(node) and _ClassState(node).stores_nothing():
        return True
    return stateless_values == "any" and _ClassState(node).stores_none()


class _ClassState:
    """The instance-state writes of one class body, read from its AST."""

    _node: ast.ClassDef
    _nodes: list[ast.AST]

    def __new__(cls, node: ast.ClassDef) -> Self:
        """Index the own-body nodes of ``node`` for the store checks."""
        self = super().__new__(cls)
        self._node = node
        self._nodes = self._own_nodes(node)
        return self

    def stores_none(self) -> bool:
        """Return True when the class never writes a private ``self._*`` attr.

        A write through ``object``/``super()``/``type(self)`` ``.__setattr__``
        (the frozen-class idiom) counts as a store too.
        """
        return not any(self._writes_private_state(n) for n in self._nodes)

    def stores_nothing(self) -> bool:
        """Return True when the class never stores instance state in its own AST.

        Applied only to a marker (``__slots__ = ()``) or a ``@dataclass``, whose
        fields the generated ``__init__`` sets; either reads as LCOM 1.0 otherwise. A
        ``object.__setattr__(self, ...)`` call counts as a store.
        """
        return not any(self._stores_self(sub) for sub in self._nodes)

    @staticmethod
    def _own_nodes(node: ast.ClassDef) -> list[ast.AST]:
        """Return the class's AST nodes, not descending into nested classes."""
        out: list[ast.AST] = []
        stack: list[ast.AST] = list(node.body)
        while stack:
            sub = stack.pop()
            out.append(sub)
            if not isinstance(sub, ast.ClassDef):
                stack.extend(ast.iter_child_nodes(sub))
        return out

    @classmethod
    def _writes_private_state(cls, sub: ast.AST) -> bool:
        if isinstance(sub, ast.Call):
            return cls._is_private_setattr(sub) or cls._mutates_private(sub)
        if isinstance(sub, ast.Subscript):
            return cls._writes_private_item(sub)
        return isinstance(sub, ast.Attribute) and cls._stores_private_attr(sub)

    @classmethod
    def _stores_private_attr(cls, sub: ast.Attribute) -> bool:
        """Return True for ``self._x = ...``."""
        return (
            isinstance(sub.ctx, ast.Store)
            and cls._is_self(sub.value)
            and sub.attr.startswith("_")
        )

    @classmethod
    def _writes_private_item(cls, sub: ast.Subscript) -> bool:
        """Return True for ``self.__dict__["_x"] = ...`` or a write into ``self._x``."""
        if cls._is_self_dict(sub.value):
            return isinstance(sub.ctx, ast.Store) and cls._is_private_name(sub.slice)
        return not isinstance(sub.ctx, ast.Load) and cls._is_private_attr(sub.value)

    @classmethod
    def _mutates_private(cls, call: ast.Call) -> bool:
        """Return True for ``self._x.append(...)`` and other in-place mutators."""
        owner = cls._mutated(call)
        if owner is None:
            return False
        if cls._is_self_dict(owner):
            return cls._has_private_key(call)
        return cls._is_private_attr(owner)

    @staticmethod
    def _mutated(call: ast.Call) -> ast.expr | None:
        """Return the object an in-place mutator call changes, if it is one."""
        func = call.func
        if isinstance(func, ast.Attribute) and func.attr in _MUTATORS:
            return func.value
        return None

    @classmethod
    def _is_self_dict(cls, node: ast.expr) -> bool:
        return (
            isinstance(node, ast.Attribute)
            and node.attr == "__dict__"
            and cls._is_self(node.value)
        )

    @classmethod
    def _has_private_key(cls, call: ast.Call) -> bool:
        """Return True when a ``self.__dict__`` mutator may touch a ``_x`` key."""
        if any(kw.arg is None or kw.arg.startswith("_") for kw in call.keywords):
            return True
        return any(cls._may_be_private_key(arg) for arg in call.args[:1])

    @classmethod
    def _may_be_private_key(cls, arg: ast.expr) -> bool:
        if isinstance(arg, ast.Constant):
            return cls._is_private_name(arg)
        if isinstance(arg, ast.Dict):
            return any(k is None or cls._is_private_name(k) for k in arg.keys)
        return True

    @classmethod
    def _is_private_attr(cls, node: ast.expr) -> bool:
        """Return True for ``self._x``, also through ``[k]`` (``self._x[k][j]``)."""
        while isinstance(node, ast.Subscript):
            if cls._is_self_dict(node.value):
                return cls._is_private_name(node.slice)
            node = node.value
        return (
            isinstance(node, ast.Attribute)
            and cls._is_self(node.value)
            and node.attr.startswith("_")
            and not node.attr.endswith("__")
        )

    @staticmethod
    def _is_self(node: ast.expr) -> bool:
        return isinstance(node, ast.Name) and node.id == "self"

    @staticmethod
    def _is_private_name(node: ast.expr) -> bool:
        return isinstance(node, ast.Constant) and str(node.value).startswith("_")

    @classmethod
    def _is_private_setattr(cls, call: ast.Call) -> bool:
        """Return True for a ``setattr``/``__setattr__`` write of a ``_x`` attr.

        A write through a named base (``Base.__setattr__(self, "_x", v)``) is
        not one.
        """
        args = cls._setattr_args(call)
        return (
            len(args) >= 2
            and cls._is_self(args[0])
            and cls._is_private_name(args[1])
            and not cls._names_a_base(call.func)
        )

    @classmethod
    def _setattr_args(cls, call: ast.Call) -> list[ast.expr]:
        """Return the (object, name, value) arguments of a setattr call, else none.

        Unbound forms (``setattr(self, ...)``, ``object``/``type(self)``
        ``.__setattr__(self, ...)``) take ``self`` first; bound forms
        (``super()``/``self`` ``.__setattr__("_x", v)``) leave it out, so it is
        put back here.
        """
        func = call.func
        if isinstance(func, ast.Name) and func.id == "setattr":
            return call.args
        if not isinstance(func, ast.Attribute) or func.attr != "__setattr__":
            return []
        bound = cls._is_bound_receiver(func.value)
        return [ast.Name("self"), *call.args] if bound else call.args

    @classmethod
    def _names_a_base(cls, func: ast.expr) -> bool:
        """Return True for ``Base.__setattr__``, whose base may be any class."""
        return isinstance(func, ast.Attribute) and not (
            cls._is_bound_receiver(func.value) or cls._is_unbound_receiver(func.value)
        )

    @classmethod
    def _is_bound_receiver(cls, receiver: ast.expr) -> bool:
        """Return True for ``self`` or ``super()``."""
        return cls._is_self(receiver) or cls._is_call_to(receiver, "super")

    @classmethod
    def _is_unbound_receiver(cls, receiver: ast.expr) -> bool:
        """Return True for ``object`` or ``type(...)``."""
        is_object = isinstance(receiver, ast.Name) and receiver.id == "object"
        return is_object or cls._is_call_to(receiver, "type")

    @staticmethod
    def _is_call_to(node: ast.expr, name: str) -> bool:
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == name
        )

    @classmethod
    def _stores_self(cls, sub: ast.AST) -> bool:
        """Return True for an instance store: attribute, setattr or ``__dict__``."""
        if isinstance(sub, ast.Attribute):
            return isinstance(sub.ctx, ast.Store) and cls._is_self(sub.value)
        if isinstance(sub, ast.Subscript):
            return isinstance(sub.ctx, ast.Store) and cls._is_self_dict(sub.value)
        return isinstance(sub, ast.Call) and cls._sets_self_attr(sub)

    @classmethod
    def _sets_self_attr(cls, call: ast.Call) -> bool:
        args = cls._setattr_args(call)
        if args:
            return cls._is_self(args[0])
        owner = cls._mutated(call)
        return owner is not None and cls._is_self_dict(owner)


def _declares_value_shape(node: ast.ClassDef) -> bool:
    """Return True for a ``@dataclass`` or an empty-``__slots__`` marker class."""
    return any(map(_is_dataclass, node.decorator_list)) or any(
        map(_is_empty_slots, node.body)
    )


def _is_plain_enum(node: ast.ClassDef) -> bool:
    """Return True for an enum whose body names no attribute of ``self``.

    Its members are its values: a method that looks one up by ``self``
    (``_LABEL[self]``) uses no field, so there is nothing for LCOM to find
    shared. One ``self.x`` anywhere in the body, ``self.value`` and a method
    call included, and the class is scored like any other: it may hold fields
    that a ``__new__``, a mixed-in base or a project class only named like an
    enum gave it.
    """
    if not any(map(_is_enum_base, node.bases)):
        return False
    return not any(
        isinstance(part, ast.Attribute) and self_field(part) for part in ast.walk(node)
    )


def _is_enum_base(base: ast.expr) -> bool:
    """Return whether ``base`` names a standard enum class, dotted or not."""
    if isinstance(base, ast.Attribute):
        return base.attr in _ENUM_BASES
    return isinstance(base, ast.Name) and base.id in _ENUM_BASES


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
    """Return True for a class LCOM cannot measure by its kind.

    That is a Protocol, TypedDict or BaseModel class, and an enum whose body
    names no attribute of ``self``.
    """
    typed = any(_bare_base(base) in _TYPE_BASES for base in node.bases)
    return typed or _is_plain_enum(node)


def _bare_base(base: ast.expr) -> str:
    """Return the bare name ``base`` is, subscripted or not, else ""."""
    target = base.value if isinstance(base, ast.Subscript) else base
    return target.id if isinstance(target, ast.Name) else ""
