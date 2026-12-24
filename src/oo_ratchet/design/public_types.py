"""The classes the public signatures and names of a tree show to a caller."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

    from oo_ratchet.core.domain.astnames import Method
    from oo_ratchet.core.domain.modules import ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["exposed"]

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_BUILDERS = ("__new__", "__init__")
_BINDINGS = (ast.TypeAlias, ast.Assign, ast.AnnAssign, ast.AugAssign)


def exposed(index: ModuleIndex, types: ProjectTypes) -> frozenset[tuple[str, str]]:
    """Return the key of each class a public name of the tree is written with.

    The public names are functions, methods, fields and constants. A class in
    the signature or the value of one, or a base of a public class, reaches a
    caller who never imports it, and ``__all__`` names what a module offers.
    ``types`` finds the class a name stands for.
    """
    found = (
        types.resolve(module, name)
        for module in index.modules()
        for stmt in module.tree.body
        for part in _public_parts(stmt)
        for name in _names(part)
    )
    return frozenset(owner.key for owner in found if owner is not None)


def _public_parts(stmt: ast.stmt) -> Iterator[ast.expr]:
    """Yield the expressions of ``stmt`` a caller of its module can see."""
    if isinstance(stmt, _FUNCTIONS):
        yield from _signature(stmt)
    elif isinstance(stmt, ast.ClassDef):
        if _is_public(stmt.name):
            yield from stmt.bases
            for member in stmt.body:
                yield from _member(member)
    else:
        yield from _value(stmt)


def _member(stmt: ast.stmt) -> Iterator[ast.expr]:
    """Yield what the member ``stmt`` of a public class shows."""
    if isinstance(stmt, _FUNCTIONS):
        yield from _signature(stmt)
    elif isinstance(stmt, ast.AnnAssign) and _is_public(ast.unparse(stmt.target)):
        yield stmt.annotation


def _signature(function: Method) -> Iterator[ast.expr]:
    """Yield the annotations of ``function`` when it is public or a constructor."""
    if not _is_public(function.name) and function.name not in _BUILDERS:
        return
    given = [a.annotation for a in ast.walk(function.args) if isinstance(a, ast.arg)]
    yield from filter(None, [*given, function.returns])


def _value(stmt: ast.stmt) -> Iterator[ast.expr]:
    """Yield what a public constant, type alias or ``__all__`` is written with."""
    if not isinstance(stmt, _BINDINGS):
        return
    if not any(_is_public(ast.unparse(t)) for t in _targets(stmt)):
        return
    if isinstance(stmt, ast.AnnAssign):
        yield stmt.annotation
    if stmt.value is not None:
        yield from _written(stmt.value)


def _targets(
    stmt: ast.TypeAlias | ast.Assign | ast.AnnAssign | ast.AugAssign,
) -> list[ast.expr]:
    """Return what ``stmt`` gives a value to."""
    if isinstance(stmt, ast.Assign):
        return stmt.targets
    return [stmt.name if isinstance(stmt, ast.TypeAlias) else stmt.target]


def _written(value: ast.expr) -> Iterator[ast.expr]:
    """Yield ``value``, or the arguments when it is a call.

    A caller of ``SHARED = Cache()`` needs the object and not the class's name.
    """
    if not isinstance(value, ast.Call):
        yield value
        return
    for given in [*value.args, *(k.value for k in value.keywords)]:
        yield from _written(given)


def _is_public(name: str) -> bool:
    return name == "__all__" or not name.startswith("_")


def _names(part: ast.expr) -> Iterator[ast.expr]:
    """Yield the names in ``part``, those in a quoted annotation included."""
    for node in ast.walk(part):
        if isinstance(node, (ast.Name, ast.Attribute)):
            yield node
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield from _quoted(node.value)


def _quoted(text: str) -> Iterator[ast.expr]:
    """Yield the names in ``text`` when it is an expression."""
    try:
        body = ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError):
        return
    yield from (n for n in ast.walk(body) if isinstance(n, (ast.Name, ast.Attribute)))
