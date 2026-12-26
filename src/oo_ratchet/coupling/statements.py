"""What one assignment or class-body statement gives to which name."""

from __future__ import annotations

import ast

from .class_body import bare_names

_Assignment = tuple[ast.expr, ast.expr | None]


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
