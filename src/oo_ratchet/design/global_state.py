"""Module-level names that functions change: Global Data."""

from __future__ import annotations

import ast
from itertools import chain
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.astnames import Method, name_of
from oo_ratchet.core.domain.findings import Finding, Rules

from .syntax_nodes import of_kind

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from oo_ratchet.core.domain.modules import Module

__all__ = ["global_state_findings"]

NAMED = 3
"""How many of the functions that change a name a finding names."""

_MUTATORS = frozenset(
    {
        "append",
        "add",
        "update",
        "pop",
        "clear",
        "setdefault",
        "extend",
        "remove",
        "discard",
        "insert",
    }
)
"""The methods that change the list, set or dictionary they are called on."""

_FIXED = frozenset(
    {"getLogger", "get_logger", "TypeVar", "ParamSpec", "TypeVarTuple", "compile"}
)
"""The calls whose result is no data: a logger, a type variable, a pattern."""

_SKIPPED = frozenset({"__all__"})
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_NAMING = (ast.MatchAs, ast.MatchStar, ast.ExceptHandler, ast.ClassDef, *_FUNCTIONS)
"""The nodes that bind the name they hold without a store."""

type _Binding = ast.Assign | ast.AnnAssign
type _Edit = tuple[str, str, int, list[ast.AST]]
"""A function's name, a name it changes, the line, and the function's nodes."""
type _Change = tuple[str, int]
"""A name and the line that changes it."""


def global_state_findings(modules: Iterable[Module]) -> list[Finding]:
    """Return a finding for each module-level name a function or method changes.

    The name is bound at the top level of one of ``modules``, or by a
    ``global`` statement. A function changes it when it rebinds it under
    ``global``, stores to or deletes one of its items, or calls one of
    ``_MUTATORS`` on it. A change at the top level only, while the module is
    imported, is none. A parameter or local of the same name is another
    name. ``__all__`` and the result of one of the ``_FIXED`` calls are left
    alone, and so is a lazy value or cache one function owns (``_is_owned``).
    There is one finding per name, at the line that binds it.
    """
    return list(chain.from_iterable(map(_in_module, modules)))


def _in_module(module: Module) -> list[Finding]:
    """Return the findings on the module-level names of ``module``."""
    bindings = _bindings(module.tree)
    bound = _bound(bindings)
    known = (set(bound) | _global_names(ast.walk(module.tree))) - _fixed(bindings)
    by: dict[str, list[_Edit]] = {}
    for edit in _changes(module.tree):
        by.setdefault(edit[1], []).append(edit)
    names = sorted(name for name in known & set(by) if not _is_owned(name, by[name]))
    return [_finding(module, name, by[name], bound) for name in names]


def _finding(
    module: Module, name: str, edits: list[_Edit], bound: dict[str, int]
) -> Finding:
    """Return the finding on ``name``, which the functions of ``edits`` change.

    ``bound`` holds the line that binds it at the top level, when one does.
    """
    labels = sorted({edit[0] for edit in edits})
    line = bound.get(name, edits[0][2])
    detail = f"changed by {_listed(labels)}"
    return module.finding(Rules.GLOBAL_STATE, Finding.Site(line, name), detail)


def _is_owned(name: str, edits: list[_Edit]) -> bool:
    """Return whether ``name`` is a lazy value or cache one function owns.

    One function makes every one of ``edits``, and it tests the name and
    returns it or a value read from it.
    """
    nodes = edits[0][3]
    lone = len({edit[0] for edit in edits}) == 1
    return lone and name in _tested(nodes) and name in _returned(nodes)


def _tested(nodes: list[ast.AST]) -> set[str]:
    """Return the names ``nodes`` test before using them.

    A name compared (``is None``, ``in``), negated, the whole test of an
    ``if``, or subscripted inside a ``try`` that catches ``KeyError``.
    """
    compares = of_kind(nodes, ast.Compare)
    sides = chain.from_iterable([c.left, *c.comparators] for c in compares)
    negated = [n.operand for n in of_kind(nodes, ast.UnaryOp)]
    asked = [n.test for n in of_kind(nodes, ast.If)]
    plain = of_kind([*sides, *negated, *asked], ast.Name)
    return {n.id for n in plain} | set(map(_root, _guarded(nodes)))


def _guarded(nodes: list[ast.AST]) -> list[ast.Subscript]:
    """Return the subscripts ``nodes`` read in a ``try`` that catches ``KeyError``."""
    tries = [t for t in of_kind(nodes, ast.Try) if _catches_key_error(t)]
    bodies = chain.from_iterable(t.body for t in tries)
    return of_kind(chain.from_iterable(map(ast.walk, bodies)), ast.Subscript)


def _catches_key_error(stmt: ast.Try) -> bool:
    """Return whether a handler of ``stmt`` names ``KeyError``."""
    types = [h.type for h in stmt.handlers if h.type]
    named = of_kind(chain.from_iterable(map(ast.walk, types)), ast.Name)
    return "KeyError" in {n.id for n in named}


def _returned(nodes: list[ast.AST]) -> set[str]:
    """Return the names the values ``nodes`` return read."""
    values = [r.value for r in of_kind(nodes, ast.Return) if r.value]
    inside = chain.from_iterable(map(ast.walk, values))
    return {n.id for n in of_kind(inside, ast.Name)}


def _listed(labels: list[str]) -> str:
    """Return the first ``NAMED`` of ``labels`` in words, and how many more."""
    more = len(labels) - NAMED
    parts = [*labels[:NAMED], f"{more} more"] if more > 0 else labels
    return " and ".join(filter(None, (", ".join(parts[:-1]), parts[-1])))


def _bindings(tree: ast.AST) -> list[_Binding]:
    """Return the statements at the top level of ``tree`` that bind a name."""
    body: list[ast.stmt] = getattr(tree, "body", [])
    return [*of_kind(body, ast.Assign), *of_kind(body, ast.AnnAssign)]


def _bound(stmts: list[_Binding]) -> dict[str, int]:
    """Return each name ``stmts`` bind, with the line of its first binding."""
    pairs = [(target, s.lineno) for s in stmts for target in _targets(s)]
    pairs.sort(key=lambda pair: -pair[1])
    return {t.id: line for t, line in pairs if isinstance(t, ast.Name)}


def _fixed(stmts: list[_Binding]) -> set[str]:
    """Return the names of ``stmts`` that hold no data, and ``__all__``."""
    fixed = [s for s in stmts if _maker(s.value) in _FIXED]
    names = of_kind(chain.from_iterable(map(_targets, fixed)), ast.Name)
    return {n.id for n in names} | _SKIPPED


def _maker(value: ast.expr | None) -> str:
    """Return the name of the function ``value`` calls, or "" when it calls none."""
    return (name_of(value) or "") if isinstance(value, ast.Call) else ""


def _targets(stmt: _Binding) -> list[ast.expr]:
    """Return what ``stmt`` stores to."""
    return stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]


def _changes(tree: ast.AST) -> Iterator[_Edit]:
    """Yield each change a function of ``tree`` makes to a name outside it."""
    for label, scope in _functions(tree, ""):
        nodes = list(ast.walk(scope))
        for name, line in _changed(nodes):
            yield label, name, line, nodes


def _functions(node: ast.AST, prefix: str) -> Iterator[tuple[str, Method]]:
    """Yield each function and method under ``node`` that is in no function.

    Each comes with its name, a method's after its class and ``prefix``. A
    function inside one of them is part of it.
    """
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _FUNCTIONS):
            yield prefix + child.name, child
        elif isinstance(child, ast.ClassDef):
            yield from _functions(child, f"{prefix}{child.name}.")
        elif not isinstance(child, ast.expr):
            yield from _functions(child, prefix)


def _changed(nodes: list[ast.AST]) -> list[_Change]:
    """Return each outer name the function of ``nodes`` changes, with the line.

    It rebinds a name it declares ``global``, or changes in place a name
    that is no parameter and no local of it.
    """
    declared = _global_names(nodes)
    stores = [n for n in of_kind(nodes, ast.Name) if not isinstance(n.ctx, ast.Load)]
    rebound = [(n.id, n.lineno) for n in stores if n.id in declared]
    shadowed = _local(nodes, stores) - declared
    return [*rebound, *(c for c in _mutated(nodes) if c[0] not in shadowed)]


def _global_names(nodes: Iterable[ast.AST]) -> set[str]:
    """Return every name a ``global`` statement among ``nodes`` declares."""
    return {name for stmt in of_kind(nodes, ast.Global) for name in stmt.names}


def _local(nodes: list[ast.AST], stores: list[ast.Name]) -> set[str]:
    """Return every name the function of ``nodes`` binds itself.

    Its parameters, the names ``stores`` bind (assignments and the targets
    of ``for``, ``with`` and comprehensions) and the names a statement or a
    pattern binds without a store (``_named``).
    """
    plain = {n.id for n in stores} | {a.arg for a in of_kind(nodes, ast.arg)}
    return plain | _named(nodes) | set(map(_imported, of_kind(nodes, ast.alias)))


def _named(nodes: list[ast.AST]) -> set[str]:
    """Return each name a pattern, a handler or a definition in ``nodes`` binds.

    A capture of ``match`` (``as name``, ``*name``, ``**name``), the name of
    an ``except`` clause, and a nested function or class.
    """
    names = [n.name for n in nodes if isinstance(n, _NAMING)]
    rests = [n.rest for n in of_kind(nodes, ast.MatchMapping)]
    return set(filter(None, [*names, *rests]))


def _imported(alias: ast.alias) -> str:
    """Return the name the import ``alias`` binds: ``a`` for ``import a.b``."""
    return alias.asname or alias.name.partition(".")[0]


def _mutated(nodes: list[ast.AST]) -> list[_Change]:
    """Return each name ``nodes`` change in place, with the line."""
    roots = [(_root(site), site.lineno) for site in _sites(nodes)]
    return [(name, line) for name, line in roots if name]


def _sites(nodes: list[ast.AST]) -> list[ast.expr]:
    """Return what ``nodes`` change in place.

    An item stored to or deleted, and the receiver of a ``_MUTATORS`` call.
    """
    items = [
        n for n in of_kind(nodes, ast.Subscript) if not isinstance(n.ctx, ast.Load)
    ]
    called = of_kind((n.func for n in of_kind(nodes, ast.Call)), ast.Attribute)
    return [*items, *(f.value for f in called if f.attr in _MUTATORS)]


def _root(node: ast.expr) -> str:
    """Return the name ``node`` is an item of, however deep, else ""."""
    while isinstance(node, ast.Subscript):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ""
