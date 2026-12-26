"""Which expressions a syntax node hands a value on in."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from .held_names import held_names
from .stored_names import stored_names
from .syntax_nodes import annotation_names, of_kind

if TYPE_CHECKING:
    from .scoped_names import Scope

__all__ = ["handed_on"]


def handed_on(node: ast.AST, scope: Scope) -> list[ast.expr]:
    """Return each expression ``node``, read in ``scope``, hands a value on in.

    A value is passed as an argument or a default, returned or yielded, or
    stored (``stored_names``). An annotation of a parameter, a field or a
    return names its classes. Only syntax is read here: no name is resolved.
    """
    match node:
        case ast.Assign() | ast.AnnAssign() | ast.AugAssign():
            return stored_names(node, scope.hidden, in_class=scope.class_body)
        case ast.FunctionDef() | ast.AsyncFunctionDef():
            return _signature(node)
        case _:
            pass
    return held_names(_passed(node))


def _passed(node: ast.AST) -> list[ast.expr | None]:
    """Return what a call, return, yield or lambda ``node`` passes on."""
    match node:
        case ast.Call(args=args, keywords=keywords):
            return [*args, *(k.value for k in keywords)]
        case ast.Return(value=value) | ast.Yield(value=value):
            return [value]
        case ast.YieldFrom(value=value):
            return [value]
        case ast.Lambda(args=args, body=body):
            return [body, *args.defaults, *args.kw_defaults]
        case _:
            pass
    return []


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.expr]:
    """Return what the annotations and defaults of ``node`` name."""
    args = node.args
    notes = [a.annotation for a in of_kind(ast.walk(args), ast.arg)]
    named = [e for n in [*notes, node.returns] for e in annotation_names(n)]
    return named + held_names([*args.defaults, *args.kw_defaults])
