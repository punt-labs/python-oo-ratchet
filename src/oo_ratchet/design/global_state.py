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

type _Binding = ast.Assign | ast.AnnAssign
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
    alone. There is one finding per name, at the line that binds it.
    """
    return list(chain.from_iterable(map(_in_module, modules)))


def _in_module(module: Module) -> list[Finding]:
    """Return the findings on the module-level names of ``module``."""
    bound = _bound(_bindings(module.tree))
    declared = _global_names(ast.walk(module.tree))
    known = (set(bound) | declared) - _fixed(_bindings(module.tree))
    by: dict[str, list[tuple[str, int]]] = {}
    for label, name, line in _changes(module.tree):
        by.setdefault(name, []).append((label, line))
    return [_finding(module, name, by[name], bound) for name in sorted(known & set(by))]


def _finding(
    module: Module, name: str, changes: list[tuple[str, int]], bound: dict[str, int]
) -> Finding:
    """Return the finding on ``name``, which the functions of ``changes`` change.

    ``bound`` holds the line that binds it at the top level, when one does.
    """
    labels = sorted({label for label, _ in changes})
    line = bound.get(name, changes[0][1])
    detail = f"changed by {_listed(labels)}"
    return module.finding(Rules.GLOBAL_STATE, Finding.Site(line, name), detail)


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


def _changes(tree: ast.AST) -> Iterator[tuple[str, str, int]]:
    """Yield each function of ``tree`` with a name it changes and the line."""
    for label, scope in _functions(tree, ""):
        for name, line in _changed(list(ast.walk(scope))):
            yield label, name, line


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
    """Return the parameters among ``nodes`` and the names ``stores`` bind."""
    return {n.id for n in stores} | {a.arg for a in of_kind(nodes, ast.arg)}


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
