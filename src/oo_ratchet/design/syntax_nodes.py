"""Which nodes of a syntax tree a rule reads: by kind, by reach or by role."""

from __future__ import annotations

import ast
import warnings
from collections.abc import Iterable, Iterator
from itertools import chain

from oo_ratchet.core.domain.astnames import Method

_LONGEST = 500
_BINDINGS = (ast.Assign, ast.AnnAssign, ast.AugAssign)


def of_kind[N: ast.AST](nodes: Iterable[ast.AST], kind: type[N]) -> list[N]:
    """Return those of ``nodes`` that are a ``kind``."""
    return [n for n in nodes if isinstance(n, kind)]


def functions_in(body: Iterable[ast.stmt]) -> list[Method]:
    """Return the functions, async or not, that are statements of ``body``.

    Of a class body these are its methods.
    """
    return [n for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def reach(root: ast.AST, closed: tuple[type[ast.AST], ...]) -> list[ast.AST]:
    """Return the nodes under ``root``, leaving out the inside of a ``closed`` node."""
    found: list[ast.AST] = []
    stack = list(ast.iter_child_nodes(root))
    while stack:
        node = stack.pop()
        found.append(node)
        if not isinstance(node, closed):
            stack.extend(ast.iter_child_nodes(node))
    return found


def arguments(inside: list[ast.AST], callees: tuple[str, ...]) -> list[ast.expr]:
    """Return the arguments of each call among ``inside`` of one of ``callees``."""
    calls = of_kind(inside, ast.Call)
    return [a for n in calls if ast.unparse(n.func) in callees for a in n.args]


def parameters(args: ast.arguments) -> set[str]:
    """Return the parameter names of ``args``, those of a lambda in a default too."""
    return {n.arg for n in of_kind(ast.walk(args), ast.arg)}


def self_attributes(nodes: Iterable[ast.AST]) -> list[ast.Attribute]:
    """Return each ``self.<name>`` among ``nodes``."""
    owned = [(n, n.value) for n in of_kind(nodes, ast.Attribute)]
    return [n for n, o in owned if isinstance(o, ast.Name) and o.id == "self"]


def quoted_names(text: str) -> Iterator[ast.expr]:
    """Yield the names in ``text`` when it is an expression.

    A quoted annotation is one. Most strings are not. One that only looks
    like code can make the parser warn, and one over ``_LONGEST`` can be
    nested too deep to read.
    """
    if len(text) > _LONGEST:
        return
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            body = ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError):
        return
    yield from (n for n in ast.walk(body) if isinstance(n, (ast.Name, ast.Attribute)))


def annotation_names(annotation: ast.expr | None) -> list[ast.expr]:
    """Return every name ``annotation`` mentions, quoted parts included."""
    if annotation is None:
        return []
    nodes = list(ast.walk(annotation))
    names: list[ast.expr] = [
        n for n in nodes if isinstance(n, (ast.Name, ast.Attribute))
    ]
    texts = [c.value for c in of_kind(nodes, ast.Constant)]
    quoted = [t for t in texts if isinstance(t, str)]
    return names + [e for text in quoted for e in quoted_names(text)]


def bare_name(node: ast.AST | None) -> str:
    """Return the name ``node`` is, or the attribute it reads, else ""."""
    if isinstance(node, ast.Name):
        return node.id
    return node.attr if isinstance(node, ast.Attribute) else ""


def says_nothing(stmt: ast.stmt) -> bool:
    """Return whether ``stmt`` is ``pass``, or a constant such as a docstring."""
    constant = isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
    return constant or isinstance(stmt, ast.Pass)


def listed_names(tree: ast.Module) -> set[str]:
    """Return every string in a top-level statement that sets ``__all__``."""
    parts = chain.from_iterable(map(ast.walk, filter(_sets_all, tree.body)))
    values = (part.value for part in of_kind(parts, ast.Constant))
    return {value for value in values if isinstance(value, str)}


def _sets_all(stmt: ast.stmt) -> bool:
    """Return whether ``stmt`` gives ``__all__`` a value."""
    names = of_kind(ast.walk(stmt), ast.Name) if isinstance(stmt, _BINDINGS) else []
    return any(n.id == "__all__" and isinstance(n.ctx, ast.Store) for n in names)
