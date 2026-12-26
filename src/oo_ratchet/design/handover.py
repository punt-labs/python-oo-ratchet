"""Which expressions a syntax node hands a value on in."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from .annotated_names import declared_names
from .held_names import held_names
from .passed_values import passed_values
from .stored_names import stored_names

if TYPE_CHECKING:
    from .scoped_names import Scope

__all__ = ["handed_on"]


def handed_on(node: ast.AST, scope: Scope) -> list[ast.expr]:
    """Return each expression ``node``, read in ``scope``, hands a value on in.

    A value is passed as an argument or a default, returned or yielded, or
    stored (``stored_names``). An annotation of a parameter, a field or a
    return, and a type parameter's bound, names its classes. Only syntax is
    read here: no name is resolved.
    """
    match node:
        case ast.Assign() | ast.AnnAssign() | ast.AugAssign():
            return stored_names(node, scope.hidden, in_class=scope.class_body)
        case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef():
            return declared_names(node)
        case _:
            pass
    return held_names(passed_values(node))
