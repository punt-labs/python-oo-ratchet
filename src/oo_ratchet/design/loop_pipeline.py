"""A ``for`` loop whose whole body builds one value: Fowler's Loops."""

from __future__ import annotations

import ast

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.function_shape import FunctionShape

from .loop_safety import rewritable
from .loop_start import rebound_names, starts_empty
from .syntax_nodes import of_kind

__all__ = ["loop_pipeline_findings"]

_GROWERS = {"append": "list", "add": "set"}
"""The methods that put one item into an accumulator, with its kind."""

_SUSPENDS = (ast.Await, ast.Yield, ast.YieldFrom)

type _Step = tuple[str, str, list[ast.expr]]
"""The name a loop adds to, its kind, and the expressions the loop evaluates."""


def loop_pipeline_findings(declarations: list[Declaration]) -> list[Finding]:
    """Return one finding per function of ``declarations`` that has such a loop.

    The loop's body is one statement, at most under one ``if`` with no
    ``else``: it appends to a list, adds to a set, stores a dictionary item or
    adds into a number. The same block binds that name to an empty value, or
    the number to a constant, and does not mention it again before the loop,
    so a comprehension, ``sum`` or a generator can build it. A loop whose
    expressions or target name it, or wait for anything, is left alone, and
    so is one an expression cannot replace (rewritable).
    """
    functions = [d for d in declarations if d.kind != "class"]
    found = map(_finding, functions, rebound_names(functions))
    return [finding for finding in found if finding is not None]


def _finding(owner: Declaration, rebound: set[str]) -> Finding | None:
    """Return the finding on the loops of ``owner``, at the first of them."""
    blocks = FunctionShape(owner).blocks()
    found = [p for block in blocks for p in _pipelines(block, rebound)]
    loops = sorted((loop.lineno, name) for loop, name in rewritable(blocks[0], found))
    if not loops:
        return None
    names = ", ".join(dict.fromkeys(name for _, name in loops))
    site = Finding.Site(loops[0][0], owner.symbol)
    return owner.module.finding(
        Rules.LOOP_PIPELINE, site, f"a for loop only builds {names}"
    )


def _pipelines(block: list[ast.stmt], rebound: set[str]) -> list[tuple[ast.For, str]]:
    """Return each loop of ``block`` that builds a value, with the value's name."""
    found: list[tuple[ast.For, str]] = []
    for index, loop in enumerate(block):
        if not isinstance(loop, ast.For) or loop.orelse:
            continue
        step = _step(loop)
        if step is not None and starts_empty(block[:index], step[0], step[1], rebound):
            found.append((loop, step[0]))
    return found


def _step(loop: ast.For) -> _Step | None:
    """Return what the whole body of ``loop`` adds to, else None."""
    body, tests = _unfiltered(loop.body)
    added = None if body is None else _added(body)
    if added is None:
        return None
    name, kind, values = added
    parts = [loop.target, loop.iter, *tests, *values]
    return None if _depends(parts, name) else (name, kind, parts)


def _unfiltered(body: list[ast.stmt]) -> tuple[ast.stmt | None, list[ast.expr]]:
    """Return the one statement of ``body``, under any one filter, and its test."""
    match body:
        case [ast.If(test=test, body=[stmt], orelse=[])]:
            return stmt, [test]
        case [stmt]:
            return stmt, []
        case _:
            return None, []


def _added(stmt: ast.stmt) -> _Step | None:
    """Return the name ``stmt`` puts one value into, its kind and the value."""
    match stmt:
        case ast.Expr(value=ast.Call() as call):
            return _grown(call)
        case ast.Assign(
            targets=[ast.Subscript(value=ast.Name(id=name), slice=key)], value=value
        ) if not of_kind(ast.walk(key), ast.Slice):
            return name, "dict", [key, value]
        case ast.AugAssign(target=ast.Name(id=name), op=ast.Add(), value=value):
            return name, "number", [value]
        case _:
            return None


def _grown(call: ast.Call) -> _Step | None:
    """Return what ``call`` appends or adds one item to."""
    match call:
        case ast.Call(
            func=ast.Attribute(value=ast.Name(id=name), attr=method),
            args=[item],
            keywords=[],
        ) if method in _GROWERS and not isinstance(item, ast.Starred):
            return name, _GROWERS[method], [item]
        case _:
            return None


def _depends(parts: list[ast.expr], name: str) -> bool:
    """Return whether one of ``parts`` names ``name`` or suspends the function."""
    nodes = [node for part in parts for node in ast.walk(part)]
    named = {node.id for node in of_kind(nodes, ast.Name)}
    return name in named or any(isinstance(node, _SUSPENDS) for node in nodes)
