"""What the statements of a module, a class body or a method bind."""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterator

from .class_body import bare_names
from .local_names import bound_names

_Assignment = tuple[ast.expr, ast.expr | None]
_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_SCOPES = (*_DEFINITIONS, ast.Lambda)


def assignments(node: ast.AST) -> list[_Assignment]:
    """Return each target of an assignment with its value; else nothing.

    Sequences are paired element by element. A star, or a value that is no
    sequence of the same length, pairs nothing: the sequence target stays whole.
    """
    value = getattr(node, "value", None)
    return [pair for target in _targets(node) for pair in _paired(target, value)]


def class_assignments(node: ast.ClassDef) -> list[_Assignment]:
    """Return the unannotated assignments of the class body, paired."""
    plain = (item for item in node.body if isinstance(item, ast.Assign))
    return [pair for item in plain for pair in assignments(item)]


def declared(node: ast.ClassDef) -> dict[str, set[str]]:
    """Return the names the class body binds: ``x: T`` or ``x = v``.

    Each comes with the names its annotation mentions. A ``ClassVar`` or a
    constant counts: on the class that holds the bundle, ``self.x`` is a use of
    ``x`` whatever binds it.
    """
    bound = ((item, name) for item in node.body for name in bare_names(_targets(item)))
    return {
        name: annotation_names(item)
        for item, name in bound
        if not name.startswith("__")
    }


def annotation_names(item: ast.AST) -> set[str]:
    """Return the names the annotation of ``item`` mentions, quoted ones too."""
    annotation = getattr(item, "annotation", None)
    nodes = ast.walk(annotation) if annotation is not None else ()
    return {_name_of(node) for node in nodes} - {""}


def bound_once(tree: ast.Module) -> list[ast.stmt]:
    """Return the top-level definitions whose name the module binds only once."""
    bound = Counter(name for item in tree.body for name in _binds(item))
    definitions = (node for node in tree.body if isinstance(node, _DEFINITIONS))
    return [node for node in definitions if bound[node.name] == 1]


def sole_definitions(tree: ast.Module) -> list[ast.stmt]:
    """Return the top-level definitions whose name nothing else can rebind.

    Unlike ``bound_once``, a binding under any statement of the module counts,
    and so does a ``global`` declaration in any function.
    """
    bound = Counter(name for node in _scope(tree.body) for name in bound_names(node))
    declarations = (n for n in ast.walk(tree) if isinstance(n, ast.Global))
    bound.update(name for node in declarations for name in node.names)
    definitions = (node for node in tree.body if isinstance(node, _DEFINITIONS))
    return [node for node in definitions if bound[node.name] == 1]


def class_binds(node: ast.ClassDef) -> set[str]:
    """Return every name the class body binds, under any statement, or slots."""
    bound = {name for item in _scope(node.body) for name in bound_names(item)}
    slots = (value for target, value in class_assignments(node) if _is_slots(target))
    parts = (part for value in slots if value for part in ast.walk(value))
    return bound | {_name_of(part) for part in parts}


def _is_slots(target: ast.expr) -> bool:
    return bare_names([target]) == ["__slots__"]


def _scope(body: list[ast.stmt]) -> Iterator[ast.AST]:
    """Yield the nodes of ``body``, not looking inside a nested scope."""
    pending: list[ast.AST] = list(body)
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, _SCOPES):
            pending.extend(ast.iter_child_nodes(node))


def _binds(item: ast.stmt) -> list[str]:
    """Return the names a top-level statement of a module binds."""
    if isinstance(item, _DEFINITIONS):
        return [item.name]
    if isinstance(item, (ast.Import, ast.ImportFrom)):
        return [(alias.asname or alias.name).partition(".")[0] for alias in item.names]
    return bare_names(_targets(item))


def _targets(node: ast.AST) -> list[ast.expr]:
    """Return what an assignment, plain or annotated, stores to; else nothing."""
    if isinstance(node, ast.Assign):
        return node.targets
    return [node.target] if isinstance(node, ast.AnnAssign) else []


def _paired(target: ast.expr, value: ast.expr | None) -> list[_Assignment]:
    match target, value:
        case (
            ast.Tuple(elts=names) | ast.List(elts=names),
            ast.Tuple(elts=values) | ast.List(elts=values),
        ) if _line_up(names, values):
            pairs = zip(names, values, strict=True)
            return [found for t, v in pairs for found in _paired(t, v)]
        case _:
            pass
    return [(target, value)]


def _line_up(targets: list[ast.expr], values: list[ast.expr]) -> bool:
    starred = any(isinstance(e, ast.Starred) for e in [*targets, *values])
    return len(targets) == len(values) and not starred


def _name_of(node: ast.AST) -> str:
    """Return the name ``node`` spells, bare or quoted, else ""."""
    if isinstance(node, ast.Name):
        return node.id
    text = getattr(node, "value", "")
    return text if isinstance(node, ast.Constant) and isinstance(text, str) else ""
