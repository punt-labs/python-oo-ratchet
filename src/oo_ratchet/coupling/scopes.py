"""Which names a module or a class body binds, and how often."""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterator

from .class_body import bare_names
from .local_names import bound_names
from .statements import class_assignments

_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_SCOPES = (*_DEFINITIONS, ast.Lambda)


def bound_once(tree: ast.Module) -> list[ast.stmt]:
    """Return the top-level definitions no other top-level statement rebinds."""
    bound = Counter(name for item in tree.body for name in _binds(item))
    return _bound_one_time(tree, bound)


def sole_definitions(tree: ast.Module) -> list[ast.stmt]:
    """Return the top-level definitions whose name nothing else can rebind.

    Unlike ``bound_once``, a binding under any statement of the module counts,
    and so does a ``global`` declaration in any function.
    """
    bound = _bound_in(tree.body)
    declarations = (n for n in ast.walk(tree) if isinstance(n, ast.Global))
    bound.update(name for node in declarations for name in node.names)
    return _bound_one_time(tree, bound)


def class_binds(node: ast.ClassDef) -> set[str]:
    """Return every name the class body binds, under any statement, or slots."""
    return set(_bound_in(node.body)) | _slot_strings(node)


def _bound_one_time(tree: ast.Module, bound: Counter[str]) -> list[ast.stmt]:
    definitions = (node for node in tree.body if isinstance(node, _DEFINITIONS))
    return [node for node in definitions if bound[node.name] == 1]


def _bound_in(body: list[ast.stmt]) -> Counter[str]:
    """Return how often each name is bound in the scope ``body`` belongs to."""
    return Counter(name for node in _scope(body) for name in bound_names(node))


def _scope(body: list[ast.stmt]) -> Iterator[ast.AST]:
    """Yield the nodes of ``body``, not looking inside a nested scope."""
    pending: list[ast.AST] = list(body)
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, _SCOPES):
            pending.extend(ast.iter_child_nodes(node))


def _slot_strings(node: ast.ClassDef) -> set[str]:
    """Return the strings a ``__slots__`` value of the class body spells."""
    slots = (
        value
        for target, value in class_assignments(node)
        if bare_names([target]) == ["__slots__"] and value is not None
    )
    parts = (part for value in slots for part in ast.walk(value))
    return {str(p.value) for p in parts if isinstance(p, ast.Constant)}


def _binds(item: ast.stmt) -> list[str]:
    """Return the names a top-level statement of a module binds."""
    if isinstance(item, _DEFINITIONS):
        return [item.name]
    if isinstance(item, (ast.Import, ast.ImportFrom)):
        return [(alias.asname or alias.name).partition(".")[0] for alias in item.names]
    if isinstance(item, ast.Assign):
        return bare_names(item.targets)
    return bare_names([item.target]) if isinstance(item, ast.AnnAssign) else []
