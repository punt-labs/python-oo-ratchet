"""An interface with one implementation beside it: Speculative Generality."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.astnames import name_of
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.shape import ClassShape

from .class_users import ClassUsers
from .syntax_nodes import listed_names

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["lone_implementation_findings"]

type _Classes = Mapping[str, list[Declaration]]
type _Layers = Mapping[str, str | None]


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
    implementation is meant (``_beside``). ``layers`` gives the layer of each
    module key, and is empty without a layer table. ``types`` finds the class
    an import names.
    """
    classes = [d for d in declarations if isinstance(d.node, ast.ClassDef)]
    pairs = list(_pairs(classes))
    if not pairs:
        return []
    users = ClassUsers(index, declarations, types)
    listed = set[str]().union(*(listed_names(m.tree) for m in index.modules()))
    return [
        interface.finding(
            Rules.LONE_IMPLEMENTATION,
            f"only {only.symbol} implements it, in the same package: one class",
        )
        for interface, only in pairs
        if interface.symbol not in listed
        and _beside(only.module, _namers(interface, users, index), layers)
    ]


def _pairs(classes: list[Declaration]) -> Iterator[tuple[Declaration, Declaration]]:
    """Yield each interface among ``classes`` with its one implementation."""
    named: dict[str, list[Declaration]] = {}
    below: dict[str, list[Declaration]] = {}
    for owner in classes:
        named.setdefault(_name(owner), []).append(owner)
        for base in _bases(owner):
            below.setdefault(base, []).append(owner)
    for owner in classes:
        top = "." not in owner.symbol and len(named[owner.symbol]) == 1
        only = _implementation(owner, classes, below) if top else None
        if only is not None and "." not in only.symbol:
            yield owner, only


def _implementation(
    interface: Declaration, classes: list[Declaration], below: _Classes
) -> Declaration | None:
    """Return the one class that implements ``interface``, or None.

    None when ``interface`` declares no interface, and when no class or more
    than one implements it. The classes that implement it are those below it
    in ``below``, the classes of the tree by the name of each base. A
    ``Protocol`` with none below it is implemented by each of ``classes`` that
    has all its methods. An implementation that is itself abstract is none.
    """
    if not _shape(interface).is_abstract:
        return None
    found = _line(interface, below) or _fitting(interface, classes)
    concrete = len(found) == 1 and not _shape(found[0]).is_abstract
    return found[0] if concrete else None


def _line(interface: Declaration, below: _Classes) -> list[Declaration]:
    """Return every class below ``interface``, at any depth."""
    found: dict[tuple[str, str], Declaration] = {}
    queue = list(below.get(_name(interface), []))
    while queue:
        owner = queue.pop()
        if owner.key not in found and owner is not interface:
            found[owner.key] = owner
            queue.extend(below.get(_name(owner), []))
    return list(found.values())


def _fitting(interface: Declaration, classes: list[Declaration]) -> list[Declaration]:
    """Return each of ``classes`` that has every method of a ``Protocol``.

    None when ``interface`` is no ``Protocol`` or declares no method: nothing
    then tells which classes are meant.
    """
    methods = set(_shape(interface).method_names())
    if "Protocol" not in _bases(interface) or not methods:
        return []
    return [
        owner
        for owner in classes
        if owner is not interface and methods <= set(_shape(owner).method_names())
    ]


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
    plain = (
        b.value if isinstance(b, ast.Subscript) else b for b in _class(owner).bases
    )
    return set(filter(None, map(name_of, plain)))
