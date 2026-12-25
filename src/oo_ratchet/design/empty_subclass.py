"""Subclasses that add nothing to their base: Collapse Hierarchy."""

from __future__ import annotations

import ast
from itertools import chain
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.astnames import Method, name_of
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.shape import ClassShape

from .class_users import ClassUsers
from .syntax_nodes import (
    arguments,
    bare_name,
    functions_in,
    listed_names,
    of_kind,
    says_nothing,
)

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
        "SystemExit", "KeyboardInterrupt", "GeneratorExit", "StopIteration",
        "StopAsyncIteration", "BaseExceptionGroup", "ExceptionGroup",
    }
)  # fmt: skip
"""The bases that make a type declaration.

The last are the builtin exceptions whose names end in no ``Error``,
``Exception`` or ``Warning``.
"""
_HOOKS = frozenset({"abstractmethod", "__init_subclass__", "metaclass"})
"""What makes a subclass of a class differ: a decorator, a method or a keyword."""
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
    above it is a type declaration (``_declares_type``) or is raised or
    caught somewhere in the tree (``_thrown``), when the tree tells it apart
    from its base by name (``_told_apart``) or raises it, and when a package
    offers it: its ``__init__`` imports it or an ``__all__`` lists it, so code
    outside the tree may rely on the name. ``types`` resolves the base
    through the imports of the module (``_inherits``), and finds the class an
    import of an ``__init__`` names. A base or a subclass whose name two
    classes of the tree share is left alone.
    """
    classes = _by_name(declarations)
    thrown = _thrown(index.modules())
    needed = _needed(index.modules()) | thrown
    empty = [
        (owner, base)
        for owner, base in _empty(declarations, classes, needed)
        if _inherits(owner, classes[base][0], types)
        and thrown.isdisjoint(above.name for above in _line(classes[base][0], classes))
    ]
    if not empty:
        return []
    users = ClassUsers(index, declarations, types)
    return [
        owner.finding(Rules.EMPTY_SUBCLASS, f"adds nothing to {base}")
        for owner, base in empty
        if not users.of(owner).offered
    ]


def _inherits(owner: Declaration, base: ast.ClassDef, types: ProjectTypes) -> bool:
    """Return whether the one base the class ``owner`` names is ``base``.

    ``types`` resolves the name through the imports of the module. A name
    that resolves to no class of the tree is a class from outside it, even
    when a class of the tree has the same name.
    """
    bases: list[ast.expr] = getattr(owner.node, "bases", [])
    found = [types.resolve(owner.module, expr) for expr in bases]
    return [above.node for above in found if above] == [base]


def _thrown(modules: Iterable[Module]) -> set[str]:
    """Return each bare name ``modules`` raise or catch: an exception class.

    ``raise Name``, ``raise Name(...)`` and every name in the type of an
    ``except`` clause.
    """
    nodes = list(chain.from_iterable(ast.walk(module.tree) for module in modules))
    raised = [_callee(n.exc) for n in of_kind(nodes, ast.Raise) if n.exc]
    handled = filter(None, (n.type for n in of_kind(nodes, ast.ExceptHandler)))
    caught = chain.from_iterable(map(ast.walk, handled))
    return set(filter(None, map(bare_name, [*raised, *caught])))


def _callee(node: ast.expr) -> ast.expr:
    """Return what ``node`` calls, or ``node`` when it is no call."""
    return node.func if isinstance(node, ast.Call) else node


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
    abstract method. Or ``node`` acts on each subclass: it defines
    ``__init_subclass__`` or has a metaclass, so the empty subclass is
    registered or built differently.
    """
    bases = set(map(name_of, node.bases))
    methods = functions_in(node.body)
    marks = {name_of(d) for m in methods for d in m.decorator_list}
    kind = ClassShape(node).is_error or bool(bases & _TYPE_BASES)
    return kind or bool(_HOOKS & (marks | _hooks(node, methods)))


def _hooks(node: ast.ClassDef, methods: list[Method]) -> set[str | None]:
    """Return the methods of ``node`` and the keywords of its class statement."""
    return {m.name for m in methods} | {k.arg for k in node.keywords}


def _needed(modules: Iterable[Module]) -> set[str]:
    """Return each bare name the tree tells apart, or lists in an ``__all__``."""
    needed: set[str] = set()
    for module in modules:
        nodes = list(ast.walk(module.tree))
        needed |= _told_apart(nodes) | listed_names(module.tree)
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
