"""Subclasses that add nothing to their base: Collapse Hierarchy."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.astnames import name_of
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.shape import ClassShape

from .class_users import ClassUsers
from .syntax_nodes import arguments, functions_in, of_kind

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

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
    needed = _needed(index.modules())
    top = [owner for owner in declarations if "." not in owner.symbol]
    based = [(owner, _base(owner, classes)) for owner in top]
    empty = [(o, base) for o, base in based if base and o.symbol not in needed]
    if not empty:
        return []
    users = ClassUsers(index, declarations, types)
    return [
        owner.finding(Rules.EMPTY_SUBCLASS, f"adds nothing to {base}")
        for owner, base in empty
        if not users.of(owner).offered
    ]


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
    found = classes.get(name, [])
    if len(classes[node.name]) != 1 or len(found) != 1 or found[0] is node:
        return ""
    return "" if any(map(_declares_type, _line(found[0], classes))) else name


def _adds_nothing(node: ast.ClassDef) -> bool:
    """Return whether ``node`` is one base and a body that says nothing.

    A second base, a keyword of the class statement (``metaclass=``, or one
    ``__init_subclass__`` takes), a decorator and a type parameter each add
    something, as does any statement but a docstring, ``pass`` and ``...``.
    """
    extras = (node.keywords, node.decorator_list, node.type_params)
    plain = len(node.bases) == 1 and not any(extras)
    return plain and all(map(_says_nothing, node.body))


def _says_nothing(stmt: ast.stmt) -> bool:
    """Return whether ``stmt`` is ``pass``, or a constant such as a docstring."""
    constant = isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
    return constant or isinstance(stmt, ast.Pass)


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
    marks = [d for m in functions_in(node.body) for d in m.decorator_list]
    abstract = any(name_of(d) == "abstractmethod" for d in marks)
    return abstract or ClassShape(node).is_error or bool(bases & _TYPE_BASES)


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
    bases = [b for n in of_kind(nodes, ast.ClassDef) for b in n.bases]
    within = [*arguments(nodes, _TYPE_CHECKS), *filter(None, handled), *bases]
    inside = [part for expr in within for part in ast.walk(expr)]
    return set(filter(None, map(_bare, [*inside, *_picked(nodes)])))


def _picked(nodes: list[ast.AST]) -> list[ast.expr | None]:
    """Return what ``nodes`` match, compare, key a dictionary by or list.

    The last are the entries of set and tuple literals.
    """
    sets, tuples = of_kind(nodes, ast.Set), of_kind(nodes, ast.Tuple)
    compared = of_kind(nodes, ast.Compare)
    return [
        *(n.cls for n in of_kind(nodes, ast.MatchClass)),
        *(side for n in compared for side in (n.left, *n.comparators)),
        *(key for n in of_kind(nodes, ast.Dict) for key in n.keys),
        *(entry for n in sets for entry in n.elts),
        *(entry for n in tuples for entry in n.elts),
    ]


def _bare(node: ast.AST | None) -> str:
    """Return the name ``node`` is, or the attribute it reads, else ""."""
    if isinstance(node, ast.Name):
        return node.id
    return node.attr if isinstance(node, ast.Attribute) else ""


def _listed(tree: ast.Module) -> set[str]:
    """Return every string in a top-level statement that sets ``__all__``."""
    lists = [s for s in tree.body if isinstance(s, _BINDINGS) and _sets_all(s)]
    parts = [part for stmt in lists for part in ast.walk(stmt)]
    values = [part.value for part in of_kind(parts, ast.Constant)]
    return {value for value in values if isinstance(value, str)}


def _sets_all(stmt: ast.stmt) -> bool:
    """Return whether ``stmt`` gives ``__all__`` a value."""
    names = of_kind(ast.walk(stmt), ast.Name)
    return any(n.id == "__all__" and isinstance(n.ctx, ast.Store) for n in names)
