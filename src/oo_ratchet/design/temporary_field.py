"""Fields one method sets and a small part of the class reads: Temporary Field."""

from __future__ import annotations

import ast
from collections import Counter
from itertools import chain
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.astnames import Method, is_property, name_of, receiver_of
from oo_ratchet.core.domain.findings import Finding, Rules

from .syntax_nodes import bare_name, functions_in, of_kind, says_nothing

if TYPE_CHECKING:
    from collections.abc import Iterable

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module

__all__ = ["temporary_field_findings"]

METHODS = 4
"""How many methods, constructors aside, a class has before a field is judged."""

READERS = 2
"""How many methods may read a field that is still temporary."""

_BUILDERS = frozenset(
    {
        "__new__",
        "__init__",
        "__post_init__",
        "__enter__",
        "__aenter__",
        "setUp",
        "asyncSetUp",
    }
)
"""The methods that make an object ready: its constructors and what opens it."""
_CACHING = frozenset({"property", "cached_property", "cache", "lru_cache"})
_CACHES = ("cache", "memo")

type _Found = tuple[str, int, str]
"""A field, the line that sets it and what the finding says."""
type _Binding = ast.Assign | ast.AnnAssign


def temporary_field_findings(
    declarations: list[Declaration], modules: Iterable[Module]
) -> list[Finding]:
    """Return a finding for each field one method sets and few methods read.

    The class among ``declarations`` has at least ``METHODS`` methods beside
    its constructors and openers (``_BUILDERS``). Those, and the methods they
    call on the object, however deep, give the field no value but ``None``.
    One other method gives it one, and one or two name it:
    at most ``READERS``, and fewer than half the methods. Nothing in
    ``modules`` names an attribute of that name outside the class, so no
    subclass, base or caller uses it. A value computed once and kept
    (``_is_kept``) is no finding, nor is a field a property reads: the
    property hands it to callers. A field a method sets back to ``None``
    or deletes, and one a dunder method or a plain setter sets, are no
    findings either (``_setter``). The symbol is ``Class.field``.
    """
    named = _attributes(module.tree for module in modules)
    return [
        owner.module.finding(
            Rules.TEMPORARY_FIELD, Finding.Site(line, f"{owner.symbol}.{name}"), detail
        )
        for owner in declarations
        for name, line, detail in _temporary(owner.node, named)
    ]


def _attributes(trees: Iterable[ast.AST]) -> Counter[str]:
    """Return how many attributes of each name ``trees`` hold."""
    nodes = chain.from_iterable(map(ast.walk, trees))
    return Counter(node.attr for node in of_kind(nodes, ast.Attribute))


def _temporary(node: ast.AST, named: Counter[str]) -> list[_Found]:
    """Return each temporary field of ``node``, none when it is no class.

    ``named`` counts the attributes of each name in the whole tree.
    """
    if not isinstance(node, ast.ClassDef):
        return []
    methods = functions_in(node.body)
    work = [m for m in methods if m.name not in _BUILDERS]
    if len(work) < METHODS:
        return []
    names = _private(node, named) - _built(node, methods)
    return list(filter(None, (_found(work, name) for name in sorted(names))))


def _private(node: ast.ClassDef, named: Counter[str]) -> set[str]:
    """Return the attribute names the tree uses nowhere but inside ``node``."""
    inside = _attributes([node])
    return {name for name, count in inside.items() if count == named[name]}


def _built(node: ast.ClassDef, methods: list[Method]) -> set[str]:
    """Return the fields construction gives a value other than ``None``.

    A constructor among ``methods`` stores it, as does a method a constructor
    calls (``_construction``), or the body of the class ``node`` declares it
    with a value (``_declared``).
    """
    made = _stores(chain.from_iterable(map(ast.walk, _construction(methods))))
    return {n.attr for n in made} | _declared(node)


def _construction(methods: list[Method]) -> list[Method]:
    """Return the ``_BUILDERS`` among ``methods`` and what they call, however deep.

    A method a builder calls on its own object runs while the object is made
    ready, so what it stores is stored at construction.
    """
    named = {m.name: m for m in methods}
    found: dict[str, Method] = {}
    queue = [named[name] for name in _BUILDERS & named.keys()]
    while queue:
        method = queue.pop()
        if method.name not in found:
            found[method.name] = method
            queue.extend(named[name] for name in _called(method) & named.keys())
    return list(found.values())


def _called(method: Method) -> set[str]:
    """Return the name of each method ``method`` calls on its own object."""
    own = set(map(id, _own(method)))
    calls = of_kind(ast.walk(method), ast.Call)
    funcs = of_kind((call.func for call in calls), ast.Attribute)
    return {func.attr for func in funcs if id(func) in own}


def _declared(node: ast.ClassDef) -> set[str]:
    """Return the names the body of ``node`` gives a value other than ``None``.

    A decorated class is taken for a dataclass: a field it declares without
    a value comes from the caller.
    """
    stmts: list[_Binding] = [
        *of_kind(node.body, ast.Assign),
        *of_kind(node.body, ast.AnnAssign),
    ]
    passed = bool(node.decorator_list)
    given = [s for s in stmts if _is_given(s.value, passed=passed)]
    targets = chain.from_iterable(map(_targets, given))
    return {n.id for n in of_kind(targets, ast.Name)}


def _is_given(value: ast.expr | None, *, passed: bool) -> bool:
    """Return whether a declaration with ``value`` gives its name a value.

    Without one it does when ``passed``: the caller passes it.
    """
    return passed if value is None else not _is_none(value)


def _targets(stmt: _Binding) -> list[ast.expr]:
    """Return what ``stmt`` stores to."""
    return stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]


def _found(work: list[Method], name: str) -> _Found | None:
    """Return the finding for the field ``name`` of the methods ``work``, or None."""
    setter = _setter(work, name)
    if setter is None:
        return None
    readers = sorted(_users(work, name) - {setter.name})
    handed = any(is_property(m) for m in work if m.name in readers)
    if handed or not _are_few(len(readers), len(work)):
        return None
    detail = f"set only by {setter.name}, read only by {' and '.join(readers)}"
    return name, _sets(setter)[name], detail


def _setter(work: list[Method], name: str) -> Method | None:
    """Return the one of ``work`` that gives ``name`` a value, when it is a finding.

    None when several do, when one of ``work`` sets the field back, and when
    the one that sets it is no ordinary method (``_is_excused``).
    """
    setters = [m for m in work if name in _sets(m)]
    if len(setters) != 1 or _is_held(work, name):
        return None
    return None if _is_excused(setters[0], name) else setters[0]


def _is_held(work: list[Method], name: str) -> bool:
    """Return whether one of ``work`` sets the field ``name`` back."""
    return any(_resets(m, name) for m in work)


def _resets(method: Method, name: str) -> bool:
    """Return whether ``method`` sets the field ``name`` to ``None`` or deletes it.

    The field is then a value held between a start step and its undo step.
    """
    blank = set(map(id, chain.from_iterable(map(_cleared, ast.walk(method)))))
    mine = [n for n in _own(method) if n.attr == name]
    return any(id(n) in blank or isinstance(n.ctx, ast.Del) for n in mine)


def _is_excused(setter: Method, name: str) -> bool:
    """Return whether ``setter`` setting the field ``name`` is no finding.

    It is a dunder method, which the language or a framework calls; a plain
    setter, which stores what the caller chose; or it keeps a value it
    computes once (``_is_kept``).
    """
    dunder = setter.name.startswith("__") and setter.name.endswith("__")
    return dunder or _is_plain_setter(setter) or _is_kept(setter, name)


def _is_plain_setter(method: Method) -> bool:
    """Return whether ``method`` only assigns its own parameters.

    Its body, after a docstring, is assignments whose values are parameters
    of the method, alone or in a tuple.
    """
    body = [stmt for stmt in method.body if not says_nothing(stmt)]
    stores = of_kind(body, ast.Assign)
    return 0 < len(body) == len(stores) and _are_parameters(method, stores)


def _are_parameters(method: Method, stores: list[ast.Assign]) -> bool:
    """Return whether every value ``stores`` assign is a parameter of ``method``."""
    values = chain.from_iterable(_parts(stmt.value) for stmt in stores)
    own = {a.arg for a in of_kind(ast.walk(method.args), ast.arg)}
    return {getattr(value, "id", "") for value in values} <= own


def _parts(value: ast.expr) -> list[ast.expr]:
    """Return the items of the tuple ``value``, or ``value`` alone."""
    return value.elts if isinstance(value, ast.Tuple) else [value]


def _users(work: list[Method], name: str) -> set[str]:
    """Return the name of each of ``work`` that names the field ``name``."""
    return {m.name for m in work if name in map(bare_name, _own(m))}


def _are_few(readers: int, methods: int) -> bool:
    """Return whether ``readers`` of ``methods`` are a small part of a class."""
    return 0 < readers <= READERS and 2 * readers < methods


def _sets(method: Method) -> dict[str, int]:
    """Return each field ``method`` gives a value other than ``None``, with the line."""
    own = set(map(id, _own(method)))
    return {n.attr: n.lineno for n in _stores(ast.walk(method)) if id(n) in own}


def _own(method: Method) -> list[ast.Attribute]:
    """Return each attribute ``method`` reads or stores on its own object.

    None for a static method, and none for a class method: what it stores
    is the state of the class.
    """
    receiver = receiver_of(method)
    marks = set(map(name_of, method.decorator_list))
    if receiver is None or "classmethod" in marks:
        return []
    found = of_kind(ast.walk(method), ast.Attribute)
    return [n for n in found if bare_name(n.value) == receiver.arg]


def _stores(nodes: Iterable[ast.AST]) -> list[ast.Attribute]:
    """Return each attribute ``nodes`` give a value other than ``None``."""
    every = list(nodes)
    blank = set(map(id, chain.from_iterable(map(_cleared, every))))
    stored = [n for n in of_kind(every, ast.Attribute) if isinstance(n.ctx, ast.Store)]
    return [n for n in stored if id(n) not in blank]


def _cleared(node: ast.AST) -> list[ast.expr]:
    """Return what ``node`` stores ``None`` or nothing to, when it is such a store."""
    if isinstance(node, (ast.Assign, ast.AnnAssign)) and _is_none(node.value):
        return _targets(node)
    return []


def _is_none(value: ast.expr | None) -> bool:
    """Return whether ``value`` is absent or the constant ``None``."""
    return value is None or (isinstance(value, ast.Constant) and value.value is None)


def _is_kept(setter: Method, name: str) -> bool:
    """Return whether ``setter`` computes the field ``name`` once and keeps it.

    The method is a property or cached, the field is named as a cache, or
    the method is lazy (``_is_lazy``).
    """
    marks = set(map(name_of, setter.decorator_list))
    cached = bool(marks & _CACHING) or any(word in name for word in _CACHES)
    return cached or _is_lazy(list(ast.walk(setter)), name)


def _is_lazy(nodes: list[ast.AST], name: str) -> bool:
    """Return whether ``nodes`` test the field ``name`` and return it.

    The test is against ``None`` or for truth (``if not self.x``), and the
    field is returned as it is or inside a call.
    """
    results = [r.value for r in of_kind(nodes, ast.Return) if r.value]
    returned = name in map(bare_name, chain.from_iterable(map(ast.walk, results)))
    return returned and name in _tested(nodes)


def _tested(nodes: list[ast.AST]) -> set[str]:
    """Return the names and attributes ``nodes`` test against ``None`` or for truth."""
    nots = [n for n in of_kind(nodes, ast.UnaryOp) if isinstance(n.op, ast.Not)]
    asked = [n.test for n in of_kind(nodes, ast.If)]
    sides = [*_identities(nodes), *(n.operand for n in nots), *asked]
    return set(map(bare_name, sides))


def _identities(nodes: list[ast.AST]) -> list[ast.expr]:
    """Return what ``nodes`` compare with ``is`` or ``is not``."""
    compares = of_kind(nodes, ast.Compare)
    return [t.left for t in compares if isinstance(t.ops[0], (ast.Is, ast.IsNot))]
