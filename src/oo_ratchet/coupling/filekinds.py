"""What a file is for, where that changes the coupling limits it is held to."""

from __future__ import annotations

import ast

LISTING = "listing"
"""A package ``__init__.py`` that only imports names and lists them."""

WIRING = "wiring"
"""A module of the entry ring, which wires the program together."""

_INIT = "__init__.py"
_LISTED = "__all__"
_PLAIN = (
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Name,
    ast.Attribute,
    ast.Starred,
    ast.BinOp,
    ast.Add,
    ast.expr_context,
)


def kind_of(tree: ast.Module, name: str, *, entry: bool) -> str:
    """Return the kind of the file ``name`` parsed as ``tree``, "" for none.

    ``entry`` says whether the layers table puts the module in its entry ring.
    A listing is the more specific kind, so an ``__init__.py`` of the entry
    ring that only lists names is a listing.
    """
    if name == _INIT and is_listing(tree):
        return LISTING
    return WIRING if entry else ""


def is_listing(tree: ast.Module) -> bool:
    """Return whether ``tree`` holds nothing but imports and ``__all__``.

    A docstring and imports under ``if TYPE_CHECKING:`` are allowed. One
    definition, or one assignment to another name, and the module has code of
    its own and is judged as any other.
    """
    return all(map(_lists, tree.body))


def _lists(node: ast.stmt) -> bool:
    """Return whether ``node`` is a statement a listing may hold."""
    if isinstance(node, ast.If):
        return _typing_only(node)
    return _imports(node) or _is_docstring(node) or _names_all(node)


def _imports(node: ast.stmt) -> bool:
    return isinstance(node, (ast.Import, ast.ImportFrom))


def _typing_only(node: ast.If) -> bool:
    """Return whether ``node`` is ``if TYPE_CHECKING:`` over imports alone."""
    test = node.test
    name = test.attr if isinstance(test, ast.Attribute) else getattr(test, "id", "")
    return name == "TYPE_CHECKING" and not node.orelse and all(map(_imports, node.body))


def _is_docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _names_all(node: ast.stmt) -> bool:
    """Return whether ``node`` writes names, and only names, to ``__all__``.

    The value is written out: string constants, lists and tuples of them,
    and other names joined with ``+``. A call or a comprehension computes the
    names, which is code of the module's own.
    """
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        targets = [node.target]
    else:
        return False
    named = all(isinstance(t, ast.Name) and t.id == _LISTED for t in targets)
    return named and (node.value is None or _written_out(node.value))


def _written_out(value: ast.expr) -> bool:
    """Return whether ``value`` is built without running any code."""
    return all(isinstance(part, _PLAIN) for part in ast.walk(value))
