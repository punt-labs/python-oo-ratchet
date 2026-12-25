"""Subclasses that add nothing to their base: Collapse Hierarchy."""

from __future__ import annotations

import ast
from itertools import chain
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.astnames import name_of
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.shape import ClassShape

from .class_users import ClassUsers
from .syntax_nodes import arguments, bare_name, functions_in, of_kind, says_nothing

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["empty_subclass_findings"]

_TYPE_CHECKS = ("isinstance", "issubclass")
_TYPE_BASES = frozenset(
    {
        "Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "ReprEnum",
        "NamedTuple", "TypedDict", "Protocol",
    }
)  # fmt: skip
_BINDINGS = (ast.Assign, ast.AnnAssign, ast.AugAssign)
_PARTS: dict[str, tuple[type[ast.AST], ...]] = {
    "bases": (ast.ClassDef,),
    "comparators": (ast.Compare,),
    "keys": (ast.Dict,),
    "elts": (ast.Set, ast.Tuple),
}
"""The lists of expressions that tell classes apart, each with its kinds of node."""

type _Classes = Mapping[str, list[ast.ClassDef]]


def empty_subclass_findings(
    declarations: list[Declaration], index: ModuleIndex, types: ProjectTypes
) -> list[Finding]:
    """Return a finding for each top-level class that adds nothing to its base.

    The class has one base, a class of the tree, and a body of nothing but a
    docstring, ``pass`` or ``...``. It is left alone when its base or a class
    above it is a type declaration (``_declares_type``), when the tree tells
    it apart from its base by name (``_told_apart``), and when a package
    offers it: its ``__init__`` imports it or an ``__all__`` lists it, so code
    outside the tree may rely on the name. Names are matched bare: a base or
    a subclass whose name two classes of the tree share is left alone.
    ``types`` finds the class an import of an ``__init__`` names.
    """
    classes = _by_name(declarations)
    empty = list(_empty(declarations, classes, _needed(index.modules())))
    if not empty:
        return []
    users = ClassUsers(index, declarations, types)
    return [
        owner.finding(Rules.EMPTY_SUBCLASS, f"adds nothing to {base}")
        for owner, base in empty
        if not users.of(owner).offered
    ]


def _empty(
    declarations: list[Declaration], classes: _Classes, needed: set[str]
) -> Iterator[tuple[Declaration, str]]:
    """Yield each top-level class that adds nothing, with its base.

    A class whose name is in ``needed`` is left out. ``classes`` are the
    classes of the tree by name.
    """
    for owner in declarations:
        base = _base(owner, classes)
        if base and "." not in owner.symbol and owner.symbol not in needed:
            yield owner, base


def _by_name(declarations: list[Declaration]) -> dict[str, list[ast.ClassDef]]:
    """Return the classes among ``declarations``, nested ones too, by bare name."""
    named: dict[str, list[ast.ClassDef]] = {}
    for node in of_kind((owner.node for owner in declarations), ast.ClassDef):
        named.setdefault(node.name, []).append(node)
    return named


def _base(owner: Declaration, classes: _Classes) -> str:
    """Return the base the class ``owner`` adds nothing to, or "" when it adds.

    Also "" when the name of ``owner`` or of its base is not that of one class
    of ``classes``, the classes of the tree by name, and when the base is a
    type declaration or has one above it.
    """
    node = owner.node
    if not isinstance(node, ast.ClassDef) or not _adds_nothing(node):
        return ""
    name = _named_base(node.bases[0])
    lone = _one(classes, node.name) is node
    return name if lone and _collapses(node, _one(classes, name), classes) else ""


def _one(classes: _Classes, name: str) -> ast.ClassDef | None:
    """Return the class called ``name`` when ``classes`` hold one, else None."""
    found = classes.get(name, [])
    return found[0] if len(found) == 1 else None


def _collapses(
    node: ast.ClassDef, base: ast.ClassDef | None, classes: _Classes
) -> bool:
    """Return whether ``node`` could be replaced by ``base``, a class of the tree.

    Not when ``base`` or a class above it is a type declaration.
    """
    if base is None or base is node:
        return False
    return not any(map(_declares_type, _line(base, classes)))


def _adds_nothing(node: ast.ClassDef) -> bool:
    """Return whether ``node`` is one base and a body that says nothing.

    A second base, a keyword of the class statement (``metaclass=``, or one
    ``__init_subclass__`` takes), a decorator and a type parameter each add
    something, as does any statement but a docstring, ``pass`` and ``...``.
    """
    extras = (node.keywords, node.decorator_list, node.type_params)
    plain = len(node.bases) == 1 and not any(extras)
    return plain and all(map(says_nothing, node.body))


def _named_base(base: ast.expr) -> str:
    """Return the bare name of ``base``, or "" when it is no plain name.

    ``Box[int]`` is none: the subclass fixes a type argument.
    """
    plain = isinstance(base, (ast.Name, ast.Attribute))
    return (name_of(base) or "") if plain else ""


def _line(base: ast.ClassDef, classes: _Classes) -> list[ast.ClassDef]:
    """Return ``base`` and every class above it that ``classes`` holds.

    A name two classes share gives both; a base from outside the tree gives
    none.
    """
    found: dict[int, ast.ClassDef] = {}
    queue = [base]
    while queue:
        node = queue.pop()
        if id(node) not in found:
            found[id(node)] = node
            names = filter(None, map(name_of, node.bases))
            queue.extend(above for name in names for above in classes.get(name, []))
    return list(found.values())


def _declares_type(node: ast.ClassDef) -> bool:
    """Return whether an empty subclass of ``node`` is a type of its own.

    ``node`` is an exception (an empty subclass is a named error type), an
    enum, a ``Protocol``, a ``TypedDict``, a ``NamedTuple``, or has an
    abstract method.
    """
    bases = set(map(name_of, node.bases))
    marks = {name_of(d) for m in functions_in(node.body) for d in m.decorator_list}
    kind = ClassShape(node).is_error or bool(bases & _TYPE_BASES)
    return kind or "abstractmethod" in marks


def _needed(modules: Iterable[Module]) -> set[str]:
    """Return each bare name the tree tells apart, or lists in an ``__all__``."""
    needed: set[str] = set()
    for module in modules:
        nodes = list(ast.walk(module.tree))
        needed |= _told_apart(nodes) | _listed(module.tree)
    return needed


def _told_apart(nodes: list[ast.AST]) -> set[str]:
    """Return each bare name ``nodes`` use to tell a class from another.

    The name is inside the arguments of ``isinstance`` or ``issubclass``, the
    type of an ``except`` clause or a base of a class; or it is a class
    pattern of ``match``, an operand of a comparison, a key of a dictionary
    literal or an entry of a set or tuple literal.
    """
    handled = [n.type for n in of_kind(nodes, ast.ExceptHandler)]
    within = [*arguments(nodes, _TYPE_CHECKS), *filter(None, handled)]
    inside = chain.from_iterable(map(ast.walk, [*within, *_each(nodes, "bases")]))
    return set(filter(None, map(bare_name, [*inside, *_picked(nodes)])))


def _picked(nodes: list[ast.AST]) -> list[ast.expr | None]:
    """Return what ``nodes`` match, compare, key a dictionary by or list.

    The last are the entries of set and tuple literals.
    """
    return [
        *(n.cls for n in of_kind(nodes, ast.MatchClass)),
        *(n.left for n in of_kind(nodes, ast.Compare)),
        *_each(nodes, "comparators"),
        *_each(nodes, "keys"),
        *_each(nodes, "elts"),
    ]


def _each(nodes: list[ast.AST], part: str) -> list[ast.expr]:
    """Return the expressions in the list ``part`` of each of ``nodes`` of its kind."""
    kinds = _PARTS[part]
    return [e for n in nodes if isinstance(n, kinds) for e in getattr(n, part)]


def _listed(tree: ast.Module) -> set[str]:
    """Return every string in a top-level statement that sets ``__all__``."""
    parts = chain.from_iterable(map(ast.walk, filter(_sets_all, tree.body)))
    values = (part.value for part in of_kind(parts, ast.Constant))
    return {value for value in values if isinstance(value, str)}


def _sets_all(stmt: ast.stmt) -> bool:
    """Return whether ``stmt`` gives ``__all__`` a value."""
    names = of_kind(ast.walk(stmt), ast.Name) if isinstance(stmt, _BINDINGS) else []
    return any(n.id == "__all__" and isinstance(n.ctx, ast.Store) for n in names)
