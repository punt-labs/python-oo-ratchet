"""The values a node passes on: arguments, results and lambda bodies."""

from __future__ import annotations

import ast

__all__ = ["passed_values"]


def passed_values(node: ast.AST) -> list[ast.expr | None]:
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
