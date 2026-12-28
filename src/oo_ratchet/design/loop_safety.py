"""Whether a loop can be written as one expression without changing behaviour."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from .syntax_nodes import of_kind

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["rewritable"]

_CLOSURES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_TRIES = (ast.Try, ast.TryStar)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def rewritable(
    body: list[ast.stmt], loops: list[tuple[ast.For, str]]
) -> list[tuple[ast.For, str]]:
    """Return those of a function ``body``'s ``loops`` that can be expressions.

    Each comes with the name it builds. It stays a loop when other code can
    see the name part built (``global``, ``nonlocal``, a nested function or
    lambda that names it), when it is inside a ``try``, and when its loop
    variable is read after it.
    """
    nodes = [node for stmt in body for node in ast.walk(stmt)]
    shared = _shared(nodes)
    tried = _tried(nodes)
    return [
        (loop, name)
        for loop, name in loops
        if name not in shared and loop not in tried and not _read_after(loop, nodes)
    ]


def _shared(nodes: list[ast.AST]) -> set[str]:
    """Return the names among ``nodes`` that code outside this body can reach."""
    inner = [n for n in nodes if isinstance(n, _CLOSURES)]
    declared = of_kind(nodes, ast.Global) + of_kind(nodes, ast.Nonlocal)
    return _names(inner).union(*[statement.names for statement in declared])


def _tried(nodes: list[ast.AST]) -> set[ast.AST]:
    """Return every node inside a ``try`` among ``nodes``."""
    tries = [n for n in nodes if isinstance(n, _TRIES)]
    return {inside for statement in tries for inside in ast.walk(statement)}


def _read_after(loop: ast.For, nodes: list[ast.AST]) -> bool:
    """Return whether a variable of ``loop`` is read on a later line.

    A read inside a later loop or comprehension that binds the name again is
    of that loop's variable, not of this one.
    """
    variables = _names([loop.target])
    end = loop.end_lineno or loop.lineno
    rebound = _bound_again(nodes, variables, end)
    mentions = of_kind(nodes, ast.Name)
    return any(_reads(n, variables, end) and n not in rebound for n in mentions)


def _reads(name: ast.Name, variables: set[str], end: int) -> bool:
    """Return whether ``name`` reads one of ``variables`` after line ``end``."""
    return name.id in variables and name.lineno > end and type(name.ctx) is ast.Load


def _bound_again(nodes: list[ast.AST], names: set[str], end: int) -> set[ast.Name]:
    """Return the mentions of ``names`` that a scope after line ``end`` rebinds."""
    later = [s for s in nodes if getattr(s, "lineno", 0) > end]
    return {mention for scope in later for mention in _own_mentions(scope, names)}


def _own_mentions(scope: ast.AST, names: set[str]) -> set[ast.Name]:
    """Return the mentions in ``scope`` of those ``names`` it binds itself.

    What it evaluates before binding them still means the outer name.
    """
    targets, before = _loop_parts(scope)
    own = names & _names(targets)
    outside = {node for part in before for node in ast.walk(part)}
    return {n for n in of_kind(ast.walk(scope), ast.Name) if n.id in own} - outside


def _loop_parts(node: ast.AST) -> tuple[list[ast.expr], list[ast.expr]]:
    """Return what ``node`` binds for each item, and what it reads first.

    Both are empty when ``node`` is no loop or comprehension.
    """
    if isinstance(node, ast.For):
        return [node.target], [node.iter]
    if isinstance(node, _COMPREHENSIONS):
        generators = node.generators
        return [g.target for g in generators], [generators[0].iter]
    return [], []


def _names(nodes: Sequence[ast.AST]) -> set[str]:
    """Return every name mentioned under ``nodes``."""
    return {n.id for node in nodes for n in of_kind(ast.walk(node), ast.Name)}
