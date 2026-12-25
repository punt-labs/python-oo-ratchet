"""Subclasses that reject what they inherit: Refused Bequest."""

from __future__ import annotations

import ast
from itertools import chain
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.astnames import name_of
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.shape import ClassShape

from .syntax_nodes import (
    arguments,
    bare_name,
    functions_in,
    of_kind,
    quoted_names,
    says_nothing,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

    from oo_ratchet.core.domain.astnames import Method
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["refused_bequest_findings"]

_NEUTRAL = frozenset({"object", "Generic"})
_ENUMS = frozenset({"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "ReprEnum"})
_TYPE_CHECKS = ("isinstance", "issubclass")
_RECEIVERS = frozenset({"self", "cls"})
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_STUB_MARK = "overload"
_TYPING_ONLY = "TYPE_CHECKING"
_DUNDERS = frozenset(
    {"__call__", "__iter__", "__len__", "__getitem__", "__contains__", "__enter__"}
)
"""The dunder methods callers use through syntax: public, as a named method is."""
_FEWEST = 2
"""How many methods the subclass, and working public methods the base, must have."""

type _Reads = tuple[set[str], set[str]]
"""The names one module mentions, and the attributes it reads off other objects."""
type _Facts = tuple[set[str], set[str], list[_Reads], set[ast.AST]]
"""The names the tree uses as a type, those it uses as a base, each module's reads.

Last, the nodes under an ``if TYPE_CHECKING:``, which only a type checker reads.
"""


def refused_bequest_findings(
    declarations: list[Declaration], index: ModuleIndex, types: ProjectTypes
) -> list[Finding]:
    """Return a finding for each class that rejects what its base gives it.

    The class has one base, a class of the tree that ``types`` resolves. It
    is reported when it overrides a working public method of that base with a
    body that only refuses (``_refused``), or when it and the tree use
    nothing of the base (``_uses_nothing``). Exceptions, enums and abstract
    classes, as the class or anywhere above it in the tree, are left alone, and
    so is a class under an ``if TYPE_CHECKING:``.
    """
    pairs = [(owner, base) for owner in declarations for base in _base(owner, types)]
    if not pairs:
        return []
    facts = _facts(index)
    found = ((owner, _detail(owner, base, types, facts)) for owner, base in pairs)
    return [o.finding(Rules.REFUSED_BEQUEST, detail) for o, detail in found if detail]


def _facts(index: ModuleIndex) -> _Facts:
    """Return how the modules of ``index`` use class names and attributes."""
    modules = [list(ast.walk(module.tree)) for module in index.modules()]
    every = list(chain.from_iterable(modules))
    return _typed(every), _parents(every), list(map(_reads, modules)), _unread(every)


def _unread(nodes: list[ast.AST]) -> set[ast.AST]:
    """Return the nodes under an ``if TYPE_CHECKING:`` among ``nodes``."""
    blocks = [n for n in of_kind(nodes, ast.If) if bare_name(n.test) == _TYPING_ONLY]
    bodies = chain.from_iterable(block.body for block in blocks)
    return set(chain.from_iterable(map(ast.walk, bodies)))


def _base(owner: Declaration, types: ProjectTypes) -> list[Declaration]:
    """Return the one base of the class ``owner`` when it is a class of the tree.

    None for a class of several bases or of a keyword (``metaclass=``), and
    for a base ``types`` does not resolve.
    """
    bases = _lone_base(owner.node)
    found = [types.resolve(owner.module, _reference(b)) for b in bases]
    return [b for b in found if b is not None and b.node is not owner.node]


def _lone_base(node: ast.AST) -> list[ast.expr]:
    """Return the base of ``node`` when it is a class of one base and no keyword."""
    if isinstance(node, ast.ClassDef) and len(node.bases) == 1 and not node.keywords:
        return node.bases
    return []


def _reference(expr: ast.expr) -> ast.expr:
    """Return the class ``expr`` names: ``Box`` for the base ``Box[int]``."""
    return expr.value if isinstance(expr, ast.Subscript) else expr


def _detail(
    owner: Declaration, base: Declaration, types: ProjectTypes, facts: _Facts
) -> str:
    """Return how the class ``owner`` rejects ``base``, or "" when it does not."""
    node = owner.node
    line, closed = _line(base, types)
    if not isinstance(node, ast.ClassDef) or node in facts[3]:
        return ""
    if any(map(_is_type, [node, *line])):
        return ""
    return _refused(node, line[0]) or _unused(node, line, facts, closed=closed)


def _unused(
    node: ast.ClassDef, line: list[ast.ClassDef], facts: _Facts, *, closed: bool
) -> str:
    """Return the detail when ``node`` uses nothing of ``line``, else "".

    Never when ``line`` is not ``closed``: a base outside the tree is above it.
    """
    nothing = closed and _uses_nothing(node, line, facts)
    return f"uses nothing of {line[0].name}" if nothing else ""


def _line(base: Declaration, types: ProjectTypes) -> tuple[list[ast.ClassDef], bool]:
    """Return ``base`` and the classes of the tree above it, and whether that is all.

    It is not all when one of them has a base from outside the tree, other
    than ``object`` and ``Generic``: what that base gives is not known.
    """
    found: list[ast.ClassDef] = []
    closed = True
    queue = [base]
    while queue:
        decl = queue.pop(0)
        node = decl.node
        if isinstance(node, ast.ClassDef) and node not in found:
            found.append(node)
            above = [types.resolve(decl.module, _reference(b)) for b in node.bases]
            queue.extend(filter(None, above))
            closed = closed and _all_known(node.bases, above)
    return found, closed


def _all_known(bases: list[ast.expr], above: list[Declaration | None]) -> bool:
    """Return whether each of ``bases`` is a class of the tree or gives nothing."""
    pairs = zip(bases, above, strict=True)
    return all(found is not None or name_of(b) in _NEUTRAL for b, found in pairs)


def _is_type(node: ast.ClassDef) -> bool:
    """Return whether ``node`` is an exception, an enum or an abstract class."""
    shape = ClassShape(node)
    enum = _ENUMS.intersection(filter(None, map(name_of, node.bases)))
    return shape.is_error or shape.is_abstract or bool(enum)


def _refused(node: ast.ClassDef, base: ast.ClassDef) -> str:
    """Return the detail for the first method of ``base`` ``node`` overrides to refuse.

    The override only raises, passes or returns nothing, and the method of
    ``base`` does work. "" when there is none.
    """
    inherited = _methods(base)
    pairs = [(m, inherited.get(m.name)) for m in _methods(node).values()]
    names = [m.name for m, above in pairs if _is_refusal(m, above)]
    return f"overrides {names[0]} to refuse it" if names else ""


def _methods(node: ast.ClassDef) -> dict[str, Method]:
    """Return the methods the body of ``node`` defines, by name.

    The last definition of a name is the method. An ``@overload`` stub is
    none: it tells a type checker a signature.
    """
    return {m.name: m for m in functions_in(node.body) if not _is_stub(m)}


def _is_stub(method: Method) -> bool:
    """Return whether ``method`` is decorated ``overload``, however it is named."""
    return _STUB_MARK in map(bare_name, method.decorator_list)


def _is_refusal(method: Method, above: Method | None) -> bool:
    """Return whether the public ``method`` refuses the work ``above`` does.

    A method is public when its name has no leading underscore or is one of
    ``_DUNDERS``.
    """
    public = method.name in _DUNDERS or not method.name.startswith("_")
    return public and above is not None and _refuses(method) and not _refuses(above)


def _refuses(method: Method) -> bool:
    """Return whether the body of ``method`` does no work.

    Each statement is a docstring, ``pass``, ``...``, a ``raise`` or a return
    of nothing.
    """
    return all(map(_does_nothing, method.body))


def _does_nothing(stmt: ast.stmt) -> bool:
    return says_nothing(stmt) or isinstance(stmt, ast.Raise) or _returns_nothing(stmt)


def _returns_nothing(stmt: ast.stmt) -> bool:
    """Return whether ``stmt`` is ``return`` or ``return None``."""
    value = stmt.value if isinstance(stmt, ast.Return) else ast.Constant(0)
    return value is None or (isinstance(value, ast.Constant) and value.value is None)


def _uses_nothing(node: ast.ClassDef, line: list[ast.ClassDef], facts: _Facts) -> bool:
    """Return whether neither ``node`` nor the tree uses what ``line`` gives it.

    ``line`` is the base of ``node`` and the classes above it. ``node`` has
    at least ``_FEWEST`` methods and its base that many working public ones.
    ``node`` names no member of ``line`` (so it overrides none and calls
    none) and never calls ``super`` or ``cls(...)``. In the tree, the base is
    no annotation and no argument of a type check, ``node`` is no base, and no
    module that mentions ``node`` reads a member of ``line`` off an object.
    """
    members = set(chain.from_iterable(map(_members, line)))
    kept = _big_enough(node, line[0]) and not _named_as_base(node, line[0], facts)
    return kept and not (
        _read_off(node.name, members, facts) or _reaches(node, members)
    )


def _named_as_base(node: ast.ClassDef, base: ast.ClassDef, facts: _Facts) -> bool:
    """Return whether the tree uses ``base`` as a type or ``node`` as a base."""
    typed, parents = facts[:2]
    return base.name in typed or node.name in parents


def _read_off(name: str, members: set[str], facts: _Facts) -> bool:
    """Return whether a module that mentions ``name`` reads one of ``members``."""
    return any(name in names and attrs & members for names, attrs in facts[2])


def _big_enough(node: ast.ClassDef, base: ast.ClassDef) -> bool:
    """Return whether ``node`` and ``base`` each have enough methods to judge."""
    public = set(ClassShape(base).public_methods())
    methods = functions_in(base.body)
    working = [m for m in methods if m.name in public and not _refuses(m)]
    return min(len(_methods(node)), len(working)) >= _FEWEST


def _members(node: ast.ClassDef) -> set[str]:
    """Return every name ``node`` defines or uses on itself.

    Its methods, the names its body assigns or annotates, and each attribute
    of ``self`` or ``cls`` anywhere inside it.
    """
    assigned = chain.from_iterable(s.targets for s in of_kind(node.body, ast.Assign))
    annotated = (s.target for s in of_kind(node.body, ast.AnnAssign))
    declared = {t.id for t in of_kind(chain(assigned, annotated), ast.Name)}
    methods = {m.name for m in functions_in(node.body)}
    return methods | declared | _attributes(ast.walk(node), own=True)


def _reaches(node: ast.ClassDef, members: set[str]) -> bool:
    """Return whether ``node`` uses what it inherits, ``members`` being its names.

    It calls ``super``, builds itself with ``cls(...)`` through the
    constructor it inherits, or names one of ``members``.
    """
    nodes = list(ast.walk(node))
    calls = {bare_name(n.func) for n in of_kind(nodes, ast.Call)}
    names = {n.id for n in of_kind(nodes, ast.Name)}
    return "cls" in calls or "super" in names or bool(_members(node) & members)


def _attributes(nodes: Iterable[ast.AST], *, own: bool) -> set[str]:
    """Return the attributes among ``nodes`` read off ``self`` or ``cls``.

    With ``own`` false, those read off anything else.
    """
    found = of_kind(nodes, ast.Attribute)
    return {a.attr for a in found if (bare_name(a.value) in _RECEIVERS) == own}


def _reads(nodes: list[ast.AST]) -> _Reads:
    """Return the names ``nodes``, a module, mention and what they read off objects."""
    names = {n.id for n in of_kind(nodes, ast.Name)}
    names |= {a.attr for a in of_kind(nodes, ast.Attribute)}
    return names, _attributes(nodes, own=False)


def _parents(nodes: list[ast.AST]) -> set[str]:
    """Return the bare name of each base of a class among ``nodes``."""
    bases = chain.from_iterable(c.bases for c in of_kind(nodes, ast.ClassDef))
    return set(filter(None, map(name_of, bases)))


def _typed(nodes: list[ast.AST]) -> set[str]:
    """Return each bare name ``nodes`` use as a type.

    The name is in an annotation of a parameter, a return or a variable,
    quoted or not, or in the arguments of ``isinstance`` or ``issubclass``.
    """
    held = [n.annotation for n in of_kind(nodes, ast.arg)]
    held += [n.annotation for n in of_kind(nodes, ast.AnnAssign)]
    held += [n.returns for n in nodes if isinstance(n, _FUNCTIONS)]
    exprs = [*filter(None, held), *arguments(nodes, _TYPE_CHECKS)]
    return set(chain.from_iterable(map(_names_in, exprs)))


def _names_in(expr: ast.expr) -> set[str]:
    """Return the bare names inside ``expr``, those of its quoted parts too."""
    inside = list(ast.walk(expr))
    texts = [c.value for c in of_kind(inside, ast.Constant) if isinstance(c.value, str)]
    quoted = chain.from_iterable(map(quoted_names, texts))
    return set(filter(None, map(bare_name, [*inside, *quoted])))
