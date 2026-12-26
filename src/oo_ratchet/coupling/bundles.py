"""The private fields-only classes of a module, read as the fields they hold."""

from __future__ import annotations

import ast
import copy
from typing import Self

from oo_ratchet.core.domain.astnames import Method

from .holdings import FieldHoldings
from .local_names import aliases
from .receivers import self_field
from .statements import bound_once, declared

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
    _holdings: FieldHoldings

    def __new__(cls, tree: ast.Module) -> Self:
        """Find the bundles among the top-level classes of ``tree``."""
        self = super().__new__(cls)
        own = _bundles(tree)
        self._fields = {n: tuple(_paths(n, own, frozenset())) for n in own}
        self._holdings = FieldHoldings(tree, frozenset(self._fields))
        return self

    def held_by(
        self, holder: ast.ClassDef, methods: list[Method]
    ) -> dict[str, tuple[str, ...]]:
        """Return the fields of ``holder`` that hold a bundle, with its fields.

        ``FieldHoldings`` says which fields those are. A field that holds
        several bundles holds the fields of each.
        """
        held: dict[str, dict[str, None]] = {}
        for field, bundle in self._holdings.of(holder, methods):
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
        unpacked = copy.deepcopy(holder)
        _Unpacker(held).generic_visit(unpacked)
        return unpacked

    @staticmethod
    def uses(method: Method, held: dict[str, tuple[str, ...]]) -> dict[int, set[str]]:
        """Return, by node id, the bundle fields each ``self.F`` of ``method`` uses.

        ``self.F.x`` uses the one field ``F.x``, and so does ``b.x`` for a local
        ``b = self.F``. Any other use hands the bundle on whole and uses every
        field of it.
        """
        if not held:
            return {}
        readers = _readers(method)
        copies = aliases(method)
        fields = ((node, self_field(node)) for node in ast.walk(method))
        used: dict[int, set[str]] = {}
        for node, name in fields:
            if name in held:
                reads = copies.get(id(node), [node])
                chains = (_chain(read, readers) for read in reads)
                used[id(node)] = set[str]().union(
                    *(_used(name, held[name], chain) for chain in chains)
                )
        return used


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
