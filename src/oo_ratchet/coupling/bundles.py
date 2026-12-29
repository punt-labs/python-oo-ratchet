"""The private fields-only classes of a module, read as the fields they hold."""

from __future__ import annotations

import ast
from collections import Counter
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_static_or_class
from oo_ratchet.core.domain.instance_exprs import Receivers

from .class_body import bare_names
from .local_names import aliases, bindings
from .scopes import bound_once, class_binds, sole_definitions
from .statements import annotation_names, assignments, class_assignments, declared
from .value_classes import ValueClasses

_NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

_Declared = dict[str, set[str]]
"""The names a class body binds, each with the names its annotation mentions."""


class FieldBundles:
    """The bundles of one module: top-level private classes of fields only.

    A bundle has a private name, no base or metaclass, no method and at least
    one name bound in its body, and the module binds its name once. A class
    that keeps one in a field keeps the bundle's fields under another name, so
    cohesion reads ``self._b.x`` as a use of the field ``x`` of ``_b``, not of
    ``_b`` whole. For the forms read, the score is the same whether the fields
    sit on the class or in the bundle. A bundle held by a bundle is opened
    too: its fields are the paths ``inner.x``.
    """

    _fields: dict[str, tuple[str, ...]]
    _holdings: _FieldHoldings

    def __new__(cls, tree: ast.Module) -> Self:
        """Find the bundles among the top-level classes of ``tree``."""
        self = super().__new__(cls)
        own = _bundles(tree)
        self._fields = {n: tuple(_paths(n, own, frozenset())) for n in own}
        self._holdings = _FieldHoldings(tree, frozenset(self._fields))
        return self

    def held_by(
        self, holder: ast.ClassDef, methods: list[Method]
    ) -> dict[str, tuple[str, ...]]:
        """Return the fields of ``holder`` that hold a bundle, with its fields.

        ``_FieldHoldings`` says which fields those are. A field that holds
        several bundles holds the fields of each.
        """
        held: dict[str, dict[str, None]] = {}
        for field, bundle in self._holdings.of(holder, methods):
            paths = self._fields.get(bundle, ())
            held.setdefault(field, {}).update(dict.fromkeys(paths))
        return {field: tuple(paths) for field, paths in held.items() if paths}

    @staticmethod
    def uses(
        method: Method, held: dict[str, tuple[str, ...]], owner: str
    ) -> dict[int, set[str]]:
        """Return, by node id, the bundle fields each ``self.F`` of ``method`` uses.

        ``self.F.x`` uses the one field ``F.x``, and so does ``b.x`` for a local
        ``b = self.F``. Any other use hands the bundle on whole and uses every
        field of it.
        """
        if not held:
            return {}
        readers = _readers(method)
        instance = Receivers([method], owner)
        copies = aliases(method, instance)
        fields = ((node, instance.field(node)) for node in ast.walk(method))
        used: dict[int, set[str]] = {}
        for node, name in fields:
            if name in held:
                reads = copies.get(id(node), [node])
                chains = (_chain(read, readers) for read in reads)
                used[id(node)] = set[str]().union(
                    *(_used(name, held[name], chain) for chain in chains)
                )
        return used


def _readers(method: Method) -> dict[int, ast.Attribute]:
    """Return, by the id of each expression, the attribute access that reads it."""
    nodes = (node for node in ast.walk(method) if isinstance(node, ast.Attribute))
    return {id(node.value): node for node in nodes}


def _chain(node: ast.AST, readers: dict[int, ast.Attribute]) -> list[str]:
    """Return the attribute names read one after another off ``node``."""
    names: list[str] = []
    reader = readers.get(id(node))
    while reader is not None:
        names.append(reader.attr)
        reader = readers.get(id(reader))
    return names


def _used(field: str, paths: tuple[str, ...], chain: list[str]) -> set[str]:
    """Return the bundle fields an access ``self.<field>.<chain>`` uses.

    The chain narrows the paths while it names one or a group of them; what
    it reads past that is not a field of the bundle and narrows nothing.
    """
    prefix = ""
    for attr in chain:
        prefix += f"{attr}."
        paths = _under(paths, prefix) or paths
    return {f"{field}.{path}" for path in paths}


def _under(paths: tuple[str, ...], prefix: str) -> tuple[str, ...]:
    """Return the paths that are ``prefix`` or lie under it."""
    return tuple(path for path in paths if f"{path}.".startswith(prefix))


def _bundles(tree: ast.Module) -> dict[str, _Declared]:
    """Return each bundle of the module with the names its body binds."""
    classes = (node for node in bound_once(tree) if isinstance(node, ast.ClassDef))
    found = {node.name: _fields_of(node) for node in classes}
    return {name: fields for name, fields in found.items() if fields}


def _fields_of(node: ast.ClassDef) -> _Declared:
    """Return the names a bundle binds; nothing when ``node`` is no bundle.

    A bundle has a private name and no base, metaclass, method or class.
    """
    name = node.name
    if not name.startswith("_") or name.startswith("__"):
        return {}
    plain = not (node.bases or node.keywords)
    return declared(node) if plain and not _has_nested(node) else {}


def _has_nested(node: ast.ClassDef) -> bool:
    """Return whether the class body holds a method or a class."""
    return any(isinstance(item, _NESTED) for item in node.body)


def _paths(name: str, own: dict[str, _Declared], above: frozenset[str]) -> list[str]:
    """Return the field paths of bundle ``name``, the bundles it holds opened."""
    inside = above | {name}
    paths: list[str] = []
    for field, names in own[name].items():
        inner = sorted(names & own.keys() - inside)
        nested = (_paths(bundle, own, inside) for bundle in inner)
        opened = [f"{field}.{path}" for group in nested for path in group]
        paths.extend(opened or [field])
    return paths


class _FieldHoldings:
    """Read, from the syntax of one module, what the fields of its classes hold.

    ``classes`` names the classes the caller asks about. A value whose class
    cannot be told from the syntax with certainty holds none of them.
    """

    _values: ValueClasses
    _local: dict[str, ast.ClassDef]

    def __new__(cls, tree: ast.Module, classes: frozenset[str]) -> Self:
        """Look for ``classes`` in the fields of the classes of ``tree``."""
        self = super().__new__(cls)
        self._values = ValueClasses(tree, classes)
        self._local = {
            n.name: n for n in sole_definitions(tree) if isinstance(n, ast.ClassDef)
        }
        return self

    def of(self, holder: ast.ClassDef, methods: list[Method]) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs of ``holder``.

        A field holds a class when the class body annotates it with the name,
        alone or inside a type such as ``_B | None``, or binds it to a value of
        that class without an annotation, or an instance method among
        ``methods`` assigns a value of that class to it on its own ``self``. A
        field may also be declared by a base class, see ``_declared``.
        """
        found = self._declared(holder).items()
        declared_pairs = [(field, name) for field, names in found for name in names]
        instance = (method for method in methods if not is_static_or_class(method))
        stored = [
            pair for method in instance for pair in self._stored(method, holder.name)
        ]
        return [*declared_pairs, *stored]

    def _declared(self, holder: ast.ClassDef) -> dict[str, list[str]]:
        """Return the names held by each field ``holder`` or a base declares.

        A base's declaration is used only along single inheritance in which
        every base is a class of this module: any class of the chain with two
        or more bases, or a base not defined here, takes nothing from any
        base. A name a lower class binds in any way hides the base's.
        """
        found = self._own(holder)
        hidden = class_binds(holder)
        for base in self._line(holder):
            inherited = self._own(base).items()
            found |= {field: names for field, names in inherited if field not in hidden}
            hidden |= class_binds(base)
        return found

    def _own(self, node: ast.ClassDef) -> dict[str, list[str]]:
        """Return the names held by each field the body of ``node`` declares."""
        own = {field: sorted(names) for field, names in declared(node).items()}
        for field, name in self._class_values(node):
            own.setdefault(field, []).append(name)
        return own

    def _line(self, node: ast.ClassDef) -> list[ast.ClassDef]:
        """Return the bases of ``node``, nearest first, of a single local chain."""
        line: list[ast.ClassDef] = []
        seen = {node.name}
        while node.bases:
            base = self._sole_base(node)
            if base is None or base.name in seen:
                return []
            line.append(base)
            seen.add(base.name)
            node = base
        return line

    def _sole_base(self, node: ast.ClassDef) -> ast.ClassDef | None:
        """Return the one base of ``node``, when it is a class of this module."""
        if len(node.bases) != 1:
            return None
        base = node.bases[0]
        plain = base.value if isinstance(base, ast.Subscript) else base
        return next((self._local.get(name) for name in bare_names([plain])), None)

    def _class_values(self, holder: ast.ClassDef) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs of ``F = value`` in the class body.

        A value that calls a name the class body itself binds is not read.
        """
        hidden = class_binds(holder)
        return [
            (field, name)
            for target, value in class_assignments(holder)
            if value is not None and hidden.isdisjoint(_called(value))
            for field in bare_names([target])
            for name in self._values.of(value, {}, Counter())
        ]

    def _stored(self, method: Method, owner: str) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs ``method`` stores on ``self``.

        An annotated store ``self.F: B = value`` holds ``B`` whatever the value.
        """
        instance = Receivers([method], owner)
        bound = bindings(method)
        local = self._values.parameters(method, bound)
        pairs: list[tuple[str, str]] = []
        for node in ast.walk(method):
            named = annotation_names(node)
            for target, value in assignments(node):
                if field := instance.field(target):
                    built = self._values.of(value, local, bound)
                    pairs.extend((field, name) for name in [*built, *named])
        return pairs


def _called(value: ast.expr) -> set[str]:
    """Return the names ``value`` calls, those of each branch of a conditional."""
    match value:
        case ast.Call(func=ast.Name(id=name)):
            return {name}
        case ast.IfExp(body=body, orelse=orelse):
            return _called(body) | _called(orelse)
        case _:
            pass
    return set()
