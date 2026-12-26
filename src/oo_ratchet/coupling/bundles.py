"""The private fields-only classes of a module, read as the fields they hold."""

from __future__ import annotations

import ast
import copy
from collections import Counter
from itertools import product
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_static_or_class

from .class_body import bare_names
from .receivers import own_nodes, self_field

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

    def __new__(cls, tree: ast.Module) -> Self:
        """Find the bundles among the top-level classes of ``tree``."""
        self = super().__new__(cls)
        own = _bundles(tree)
        self._fields = {n: tuple(_paths(n, own, frozenset())) for n in own}
        return self

    def held_by(
        self, holder: ast.ClassDef, methods: list[Method]
    ) -> dict[str, tuple[str, ...]]:
        """Return the fields of ``holder`` that hold a bundle, with its fields.

        A field holds a bundle when the class body annotates it with the
        bundle's name, alone or inside a type such as ``_B | None``, or an
        instance method among ``methods`` assigns a call of the bundle to it
        on its own ``self``. A field that holds several bundles holds the
        fields of each.
        """
        held: dict[str, dict[str, None]] = {}
        for field, bundle in [*_annotated(holder), *_stored(methods)]:
            paths = self._fields.get(bundle, ())
            held.setdefault(field, {}).update(dict.fromkeys(paths))
        return {field: tuple(paths) for field, paths in held.items() if paths}

    @staticmethod
    def unpacked(
        holder: ast.ClassDef, held: dict[str, tuple[str, ...]]
    ) -> ast.ClassDef:
        """Return ``holder`` with each ``self.F.x`` of a bundle spelled ``self.<F.x>``.

        The checks for instance state then read a write through a bundle as
        the write of a field on the class.
        """
        if not held:
            return holder
        return _Unpacker(held).visit(copy.deepcopy(holder))

    @staticmethod
    def uses(method: Method, held: dict[str, tuple[str, ...]]) -> dict[int, set[str]]:
        """Return, by node id, the bundle fields each ``self.F`` of ``method`` uses.

        ``self.F.x`` uses the one field ``F.x``. Any other ``self.F`` hands the
        bundle on whole and uses every field of it.
        """
        if not held:
            return {}
        readers = _readers(method)
        fields = ((node, self_field(node)) for node in ast.walk(method))
        return {
            id(node): _used(name, held[name], _chain(node, readers))
            for node, name in fields
            if name in held
        }


class _Unpacker(ast.NodeTransformer):
    """Spell ``self.F.x``, a field of the bundle held by ``F``, as one name."""

    _held: dict[str, tuple[str, ...]]

    def __new__(cls, held: dict[str, tuple[str, ...]]) -> Self:
        """Unpack the fields of ``held``."""
        self = super().__new__(cls)
        self._held = held
        return self

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        names: list[str] = []
        owner: ast.expr = node
        while isinstance(owner, ast.Attribute):
            names.insert(0, owner.attr)
            owner = owner.value
        is_own = isinstance(owner, ast.Name) and owner.id == "self"
        if not is_own or ".".join(names[1:]) not in self._held.get(names[0], ()):
            return self.generic_visit(node)
        return ast.Attribute(value=owner, attr=".".join(names), ctx=node.ctx)


def _annotated(holder: ast.ClassDef) -> list[tuple[str, str]]:
    """Return a (field, name) pair for each name a field's annotation mentions."""
    declared = _declared(holder).items()
    return [(field, name) for field, names in declared for name in sorted(names)]


def _stored(methods: list[Method]) -> list[tuple[str, str]]:
    """Return the (field, class name) pairs instance methods store on ``self``."""
    instance = (method for method in methods if not is_static_or_class(method))
    return [p for method in instance for n in own_nodes(method) for p in _built(n)]


def _built(node: ast.AST) -> list[tuple[str, str]]:
    """Return the (field, class name) pairs of a ``self.F = B(...)`` store.

    An annotated store ``self.F: B = value`` holds ``B`` whatever the value.
    """
    value = getattr(node, "value", None)
    called = bare_names([value.func]) if isinstance(value, ast.Call) else []
    named = [*called, *sorted(_annotation_names(node))]
    fields = filter(None, map(self_field, _targets(node)))
    return list(product(fields, named))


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
    found = {node.name: _fields_of(node) for node in _bound_once(tree)}
    return {name: fields for name, fields in found.items() if fields}


def _bound_once(tree: ast.Module) -> list[ast.ClassDef]:
    """Return the top-level classes whose name the module binds only once."""
    bound = Counter(name for item in tree.body for name in _binds(item))
    classes = (node for node in tree.body if isinstance(node, ast.ClassDef))
    return [node for node in classes if bound[node.name] == 1]


def _binds(item: ast.stmt) -> list[str]:
    """Return the names a top-level statement of a module binds."""
    if isinstance(item, _NESTED):
        return [item.name]
    if isinstance(item, (ast.Import, ast.ImportFrom)):
        return [(alias.asname or alias.name).partition(".")[0] for alias in item.names]
    return bare_names(_targets(item))


def _fields_of(node: ast.ClassDef) -> _Declared:
    """Return the names a bundle binds; nothing when ``node`` is no bundle.

    A bundle has a private name and no base, metaclass, method or class.
    """
    name = node.name
    if not name.startswith("_") or name.startswith("__"):
        return {}
    plain = not (node.bases or node.keywords)
    return _declared(node) if plain and not _has_nested(node) else {}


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


def _declared(node: ast.ClassDef) -> _Declared:
    """Return the names the class body binds: ``x: T`` or ``x = v``.

    A ``ClassVar`` or a constant counts: on the class that holds the bundle,
    ``self.x`` is a use of ``x`` whatever binds it.
    """
    bound = ((item, name) for item in node.body for name in bare_names(_targets(item)))
    return {
        name: _annotation_names(item)
        for item, name in bound
        if not name.startswith("__")
    }


def _annotation_names(item: ast.AST) -> set[str]:
    """Return the names the annotation of ``item`` mentions, quoted ones too."""
    annotation = getattr(item, "annotation", None)
    nodes = ast.walk(annotation) if annotation is not None else ()
    return {_name_of(node) for node in nodes} - {""}


def _name_of(node: ast.AST) -> str:
    """Return the name ``node`` spells, bare or quoted, else ""."""
    if isinstance(node, ast.Name):
        return node.id
    text = getattr(node, "value", "")
    return text if isinstance(node, ast.Constant) and isinstance(text, str) else ""


def _targets(node: ast.AST) -> list[ast.expr]:
    """Return what an assignment, plain or annotated, stores to; else nothing."""
    if isinstance(node, ast.Assign):
        return node.targets
    return [node.target] if isinstance(node, ast.AnnAssign) else []
