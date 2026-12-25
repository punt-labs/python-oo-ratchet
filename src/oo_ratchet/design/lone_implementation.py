"""An interface with one implementation beside it: Speculative Generality."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.astnames import name_of
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.shape import ClassShape

from .class_users import ClassUsers, Users
from .syntax_nodes import listed_names

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["lone_implementation_findings"]

type _Classes = Mapping[tuple[str, str], list[Declaration]]
type _Layers = Mapping[str, str | None]
type _Imports = Mapping[str, set[str]]
type _Pair = tuple[Declaration, Declaration]


def lone_implementation_findings(
    declarations: list[Declaration],
    index: ModuleIndex,
    types: ProjectTypes,
    layers: _Layers,
) -> list[Finding]:
    """Return a finding for each interface with one implementation beside it.

    The interface is a top-level abstract class or ``Protocol`` whose name no
    other class of the tree has, and exactly one class of the tree implements
    it (``_implementation``). It is reported when nothing shows that a second
    implementation is meant (``_beside``) and the code that names it could
    name the implementation instead (``_below_it``). ``layers`` gives the
    layer of each module key, and is empty without a layer table. ``types``
    finds the class an import names.
    """
    classes = [d for d in declarations if isinstance(d.node, ast.ClassDef)]
    pairs = _unmatched(list(_pairs(classes, types)), classes)
    if not pairs:
        return []
    users = ClassUsers(index, declarations, types)
    listed = set[str]().union(*(listed_names(m.tree) for m in index.modules()))
    kept = [pair for pair in pairs if pair[0].symbol not in listed]
    imports = _imports(index)
    return [
        interface.finding(
            Rules.LONE_IMPLEMENTATION,
            f"only {only.symbol} implements it, in the same package: one class",
        )
        for interface, only in kept
        if _beside(only.module, _namers(interface, users, index), layers)
        and not _below_it(users.of(interface), (interface, only), imports)
    ]


def _pairs(classes: list[Declaration], types: ProjectTypes) -> Iterator[_Pair]:
    """Yield each interface among ``classes`` with its one implementation.

    Both are top-level classes, and no other class has the interface's name.
    ``types`` resolves the bases of each class.
    """
    names = Counter(map(_name, classes))
    below = _below(classes, types)
    for owner in filter(_top, classes):
        only = _implementation(owner, below) if names[owner.symbol] == 1 else None
        if only is not None and _top(only):
            yield owner, only


def _below(
    classes: list[Declaration], types: ProjectTypes
) -> dict[tuple[str, str], list[Declaration]]:
    """Return ``classes`` by the key of each base that is a class of the tree.

    ``types`` resolves a base through the imports of the module. A base it
    does not resolve is a class from outside the tree, whatever its name.
    """
    below: dict[tuple[str, str], list[Declaration]] = {}
    for owner in classes:
        found = (types.resolve(owner.module, base) for base in _plain_bases(owner))
        for base in filter(None, found):
            below.setdefault(base.key, []).append(owner)
    return below


def _top(owner: Declaration) -> bool:
    """Return whether the class ``owner`` is at the top level of its module."""
    return "." not in owner.symbol


def _implementation(interface: Declaration, below: _Classes) -> Declaration | None:
    """Return the one class that implements ``interface``, or None.

    None when ``interface`` declares no interface, and when no class or more
    than one implements it. The classes that implement it are those below it
    in ``below``, the classes of the tree by the key of each base. A class
    that only has the methods of a ``Protocol`` does not count as its one
    implementation: its module does not know the ``Protocol``, which is how a
    caller names what it needs of a class it must not import, and how the
    tests hand it another. An implementation that is itself abstract is none.
    """
    if not _shape(interface).is_abstract:
        return None
    found = _line(interface, below)
    concrete = len(found) == 1 and not _shape(found[0]).is_abstract
    return found[0] if concrete else None


def _unmatched(pairs: list[_Pair], classes: list[Declaration]) -> list[_Pair]:
    """Return those of ``pairs`` whose interface no third class fits.

    A class that has every method of a ``Protocol`` can stand in for it
    without naming it. With such a class beside the one implementation, the
    ``Protocol`` is the only type both have.
    """
    return [
        (interface, only)
        for interface, only in pairs
        if not {c.key for c in _fitting(interface, classes)} - {interface.key, only.key}
    ]


def _fitting(interface: Declaration, classes: list[Declaration]) -> list[Declaration]:
    """Return each of ``classes`` that has every method of the ``Protocol`` given.

    None when ``interface`` is no ``Protocol`` or declares no method.
    """
    methods = set(_shape(interface).method_names())
    wanted = methods if "Protocol" in _bases(interface) else set[str]()
    return [c for c in classes if wanted and wanted <= set(_shape(c).method_names())]


def _line(interface: Declaration, below: _Classes) -> list[Declaration]:
    """Return every class below ``interface``, at any depth."""
    found: dict[tuple[str, str], Declaration] = {}
    queue = list(below.get(interface.key, []))
    while queue:
        owner = queue.pop()
        if owner.key not in found and owner is not interface:
            found[owner.key] = owner
            queue.extend(below.get(owner.key, []))
    return list(found.values())


def _namers(
    interface: Declaration, users: ClassUsers, index: ModuleIndex
) -> list[Module] | None:
    """Return the modules that name ``interface``, its own first.

    None when a package offers it: code outside the tree may then implement it.
    """
    found = users.of(interface)
    if found.offered:
        return None
    others = [index.get(key) for key in sorted(found.modules)]
    return [interface.module, *(m for m in others if m is not None)]


def _beside(only: Module, namers: list[Module] | None, layers: _Layers) -> bool:
    """Return whether every one of ``namers`` is beside the implementation.

    ``only`` is the module of the one implementation. A module is beside it in
    the same package and the same layer of ``layers``. A port in an inner
    layer with its adapter further out is not: the layers need that interface.
    A module of another package or layer that names the interface can be given
    another implementation, such as a fake in the tests, which are not read.
    """
    if namers is None:
        return False
    place = (only.package, layers.get(only.key))
    return all((m.package, layers.get(m.key)) == place for m in namers)


def _below_it(found: Users, pair: _Pair, imports: _Imports) -> bool:
    """Return whether a module the implementation depends on names the interface.

    ``found`` is who uses the interface of ``pair`` and ``imports`` the modules
    each module imports. A module that the implementation's module imports,
    directly or through others, cannot import the implementation in turn: that
    would close a cycle. So the interface is what lets the two be separate
    modules. A module that already imports the implementation's module adds no
    import by naming the implementation, and does not count. The interface's
    own module counts when it names the interface outside the class itself.
    """
    interface, only = pair
    home = only.module.key
    own: set[str] = {interface.module.key} if found.within else set()
    below = (found.modules | own) & _reached(home, imports)
    return any(home not in imports.get(key, ()) for key in below)


def _reached(home: str, imports: _Imports) -> set[str]:
    """Return the modules the module ``home`` imports, at any distance.

    Its own key is left out, also when an import chain returns to it.
    """
    seen: set[str] = set()
    queue = [home]
    while queue:
        fresh = imports.get(queue.pop(), set()) - seen
        seen |= fresh
        queue.extend(fresh)
    return seen - {home}


def _imports(index: ModuleIndex) -> dict[str, set[str]]:
    """Return, for each module key, the keys of the modules of the tree it imports.

    Every import statement counts, wherever it sits: one inside a function or
    under ``TYPE_CHECKING`` too.
    """
    names = LayerImports(index)
    keys = {names.canonical_name(m): m.key for m in index.modules()}
    return {
        m.key: {keys[target] for _, _, target in names.imports(m)}
        for m in index.modules()
    }


def _shape(owner: Declaration) -> ClassShape:
    """Return the shape of the class ``owner``."""
    return ClassShape(_class(owner))


def _class(owner: Declaration) -> ast.ClassDef:
    """Return the class statement of ``owner``, which declares a class."""
    if not isinstance(owner.node, ast.ClassDef):
        raise TypeError(owner.symbol)
    return owner.node


def _name(owner: Declaration) -> str:
    """Return the bare name of the class ``owner``."""
    return owner.symbol.rpartition(".")[2]


def _bases(owner: Declaration) -> set[str]:
    """Return the bare name of each base of ``owner``; ``Box[int]`` is ``Box``."""
    return set(filter(None, map(name_of, _plain_bases(owner))))


def _plain_bases(owner: Declaration) -> list[ast.expr]:
    """Return each base of ``owner`` without its type arguments."""
    bases = _class(owner).bases
    return [b.value if isinstance(b, ast.Subscript) else b for b in bases]
