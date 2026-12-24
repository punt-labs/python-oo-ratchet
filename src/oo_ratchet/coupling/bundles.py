"""The private fields-only classes of a module, read as the fields they hold."""

from __future__ import annotations

import ast
from collections import Counter
from typing import Self

from oo_ratchet.core.domain.astnames import Method

from .receivers import own_nodes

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
        bound = Counter(name for item in tree.body for name in _binds(item))
        classes = (node for node in tree.body if isinstance(node, ast.ClassDef))
        once = (node for node in classes if bound[node.name] == 1)
        found = {node.name: _declared(node) for node in once if _is_bundle(node)}
        own = {name: declared for name, declared in found.items() if declared}
        self._fields = {n: tuple(_paths(n, own, frozenset())) for n in own}
        return self

    def held_by(
        self, holder: ast.ClassDef, methods: list[Method]
    ) -> dict[str, tuple[str, ...]]:
        """Return the fields of ``holder`` that hold a bundle, with its fields.

        A field holds a bundle when the class body annotates it with the
        bundle's name, alone or inside a type such as ``_B | None``, or one of
        ``methods`` assigns a call of the bundle to it on its own ``self``. A
        field that holds several bundles holds the fields of each.
        """
        declared = _declared(holder).items()
        pairs = [(field, name) for field, names in declared for name in sorted(names)]
        pairs += [p for method in methods for n in own_nodes(method) for p in _built(n)]
        held: dict[str, dict[str, None]] = {}
        for field, bundle in pairs:
            held.setdefault(field, {}).update(
                dict.fromkeys(self._fields.get(bundle, ()))
            )
        return {field: tuple(paths) for field, paths in held.items() if paths}

    @staticmethod
    def uses(method: Method, held: dict[str, tuple[str, ...]]) -> dict[int, set[str]]:
        """Return, by node id, the bundle fields each ``self.F`` of ``method`` uses.

        ``self.F.x`` uses the one field ``F.x``. Any other ``self.F`` hands the
        bundle on whole and uses every field of it.
        """
        if not held:
            return {}
        readers = _readers(method)
        fields = ((node, _self_field(node)) for node in ast.walk(method))
        return {
            id(node): _used(name, held[name], _chain(node, readers))
            for node, name in fields
            if name in held
        }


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
    it reads past that is not a field of the bundle.
    """
    prefix = ""
    for attr in chain:
        prefix += f"{attr}."
        narrowed = tuple(path for path in paths if f"{path}.".startswith(prefix))
        if not narrowed:
            break
        paths = narrowed
    return {f"{field}.{path}" for path in paths}


def _paths(name: str, own: dict[str, _Declared], above: frozenset[str]) -> list[str]:
    """Return the field paths of bundle ``name``, the bundles it holds opened."""
    paths: list[str] = []
    for field, names in own[name].items():
        inner = sorted(n for n in names if n in own and n not in above | {name})
        nested = (_paths(bundle, own, above | {name}) for bundle in inner)
        opened = [f"{field}.{path}" for group in nested for path in group]
        paths.extend(opened or [field])
    return paths


def _is_bundle(node: ast.ClassDef) -> bool:
    """Return whether ``node`` has a private name, no base, method or class."""
    if not node.name.startswith("_") or node.name.startswith("__"):
        return False
    if node.bases or node.keywords:
        return False
    return not any(isinstance(n, _NESTED) for n in node.body)


def _binds(item: ast.stmt) -> list[str]:
    """Return the names a top-level statement of a module binds."""
    if isinstance(item, _NESTED):
        return [item.name]
    if isinstance(item, (ast.Import, ast.ImportFrom)):
        return [(alias.asname or alias.name).partition(".")[0] for alias in item.names]
    return _names(_targets(item))


def _declared(node: ast.ClassDef) -> _Declared:
    """Return the names the class body binds: ``x: T`` or ``x = v``.

    A ``ClassVar`` or a constant counts: on the class that holds the bundle,
    ``self.x`` is a use of ``x`` whatever binds it.
    """
    bound = ((item, name) for item in node.body for name in _names(_targets(item)))
    return {
        name: _annotation_names(item)
        for item, name in bound
        if not name.startswith("__")
    }


def _annotation_names(item: ast.AST) -> set[str]:
    """Return the names the annotation of ``item`` mentions, quoted ones too."""
    annotation = getattr(item, "annotation", None)
    if annotation is None:
        return set()
    nodes = list(ast.walk(annotation))
    quoted = {n.value for n in nodes if isinstance(n, ast.Constant)}
    return {*_names(nodes), *(text for text in quoted if isinstance(text, str))}


def _built(node: ast.AST) -> list[tuple[str, str]]:
    """Return the (field, class name) pairs of a ``self.F = B(...)`` store.

    An annotated store ``self.F: B = value`` holds ``B`` whatever the value.
    """
    value = getattr(node, "value", None)
    called = _names([value.func]) if isinstance(value, ast.Call) else []
    named = [*called, *sorted(_annotation_names(node))]
    fields = [field for target in _targets(node) if (field := _self_field(target))]
    return [(field, bundle) for field in fields for bundle in named]


def _targets(node: ast.AST) -> list[ast.expr]:
    """Return what an assignment, plain or annotated, stores to; else nothing."""
    if isinstance(node, ast.Assign):
        return node.targets
    return [node.target] if isinstance(node, ast.AnnAssign) else []


def _names(nodes: list[ast.AST] | list[ast.expr]) -> list[str]:
    """Return the identifiers among ``nodes`` that are bare names."""
    return [node.id for node in nodes if isinstance(node, ast.Name)]


def _self_field(node: ast.AST) -> str:
    """Return X when ``node`` is ``self.X``, else ""."""
    if not isinstance(node, ast.Attribute):
        return ""
    owner = node.value
    return node.attr if isinstance(owner, ast.Name) and owner.id == "self" else ""
