"""Which class names a tree hands to other code, as the class or an instance."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from .syntax_nodes import of_kind, quoted_names

if TYPE_CHECKING:
    from collections.abc import Iterable

    from oo_ratchet.core.domain.modules import Module

__all__ = ["handed_on"]

_KEPT = (ast.Assign, ast.AnnAssign, ast.NamedExpr, ast.Return, ast.Yield)
_HELD = (ast.Tuple, ast.List, ast.Set)


def handed_on(modules: Iterable[Module]) -> frozenset[str]:
    """Return the names the tree of ``modules`` passes on or takes as a value.

    A name counts when it, or a call of it, is an argument, a default, the
    value of an assignment or a ``return``, or an item of a collection; when
    an annotation names it; and when a class has it as a base. Such code holds
    the class or an instance of it as an object. A call of one of its methods
    (``Name.method()``, ``Name().method()``), a method read and an entry of
    ``__all__`` do not count: they use the class as a set of functions.
    """
    nodes = [node for module in modules for node in ast.walk(module.tree)]
    values = [value for node in nodes for value in _values(node)]
    typed = [name for node in nodes for name in _annotated(node)]
    return frozenset(map(_name, [*values, *typed])) - {""}


def _values(node: ast.AST) -> list[ast.expr]:
    """Return the expressions ``node`` passes on, keeps or names as a base."""
    if isinstance(node, ast.Call):
        return node.args + [keyword.value for keyword in node.keywords]
    if isinstance(node, ast.arguments):
        return node.defaults + [d for d in node.kw_defaults if d is not None]
    if isinstance(node, ast.ClassDef):
        return node.bases
    return _stored(node)


def _stored(node: ast.AST) -> list[ast.expr]:
    """Return what ``node`` assigns, returns or puts in a collection."""
    if isinstance(node, _KEPT):
        return [node.value] if node.value is not None else []
    if isinstance(node, ast.Dict):
        return node.values
    return node.elts if isinstance(node, _HELD) else []


def _annotated(node: ast.AST) -> list[ast.expr]:
    """Return each name in the annotation ``node`` carries, quoted or not."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        note = node.returns
    else:
        note = node.annotation if isinstance(node, (ast.arg, ast.AnnAssign)) else None
    parts = list(ast.walk(note)) if note is not None else []
    quoted = [name for text in _strings(parts) for name in quoted_names(text)]
    return [*of_kind(parts, ast.Name), *quoted]


def _strings(parts: list[ast.AST]) -> list[str]:
    """Return each string constant among ``parts``."""
    values = (part.value for part in of_kind(parts, ast.Constant))
    return [value for value in values if isinstance(value, str)]


def _name(value: ast.expr) -> str:
    """Return the name ``value`` is or calls, else ""."""
    target = value.func if isinstance(value, ast.Call) else value
    return target.id if isinstance(target, ast.Name) else ""
