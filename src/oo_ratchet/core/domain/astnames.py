"""Read the names decorators, bases, annotations and ``__slots__`` spell."""

from __future__ import annotations

import ast

type Method = ast.FunctionDef | ast.AsyncFunctionDef


def name_of(node: ast.expr) -> str | None:
    """Return the bare name a decorator, base or call expression refers to."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def is_property(method: Method) -> bool:
    """Return whether the method is a ``property`` or ``cached_property``."""
    return any(
        name_of(d) in {"property", "cached_property"} for d in method.decorator_list
    )


def is_setter(method: Method) -> bool:
    """Return whether the method is a property setter or deleter."""
    return any(
        isinstance(d, ast.Attribute) and d.attr in {"setter", "deleter"}
        for d in method.decorator_list
    )


def receiver_of(kind: str, node: ast.AST) -> ast.arg | None:
    """Return the ``self``/``cls`` parameter of a non-static method, else None.

    ``kind`` is the declaration kind; only ``"method"`` has a receiver.
    """
    if kind != "method" or not isinstance(
        node, (ast.FunctionDef, ast.AsyncFunctionDef)
    ):
        return None
    positional = node.args.posonlyargs + node.args.args
    named = bool(positional) and positional[0].arg in {"self", "cls"}
    if named and not any(name_of(d) == "staticmethod" for d in node.decorator_list):
        return positional[0]
    return None


def is_static_or_class(item: Method) -> bool:
    """Return whether the method is a ``staticmethod`` or ``classmethod``."""
    marks = {"staticmethod", "classmethod"}
    for dec in item.decorator_list:
        if isinstance(dec, ast.Name) and dec.id in marks:
            return True
        if isinstance(dec, ast.Attribute) and dec.attr in marks:
            return True
    return False


def is_classvar(annotation: ast.expr) -> bool:
    """Return whether the annotation is ``ClassVar`` or ``Final``."""
    target = annotation.value if isinstance(annotation, ast.Subscript) else annotation
    if isinstance(target, ast.Name):
        return target.id in {"ClassVar", "Final"}
    return isinstance(target, ast.Attribute) and target.attr in {
        "ClassVar",
        "Final",
    }


def slot_names(node: ast.ClassDef) -> set[str] | None:
    """Return the literal ``__slots__`` names, or None if not literal."""
    value = _slots_value(node)
    if value is None:
        return None
    elts = _slot_elements(value)
    names = [e.value for e in elts if isinstance(e, ast.Constant)]
    strings = {n for n in names if isinstance(n, str)}
    return strings if len(strings) == len(elts) else None


def _slots_value(node: ast.ClassDef) -> ast.expr | None:
    assigns = (item for item in node.body if isinstance(item, ast.Assign))
    return next(
        (
            a.value
            for a in assigns
            if any(isinstance(t, ast.Name) and t.id == "__slots__" for t in a.targets)
        ),
        None,
    )


def _slot_elements(value: ast.expr) -> list[ast.expr | None]:
    if isinstance(value, (ast.Tuple, ast.List, ast.Set)):
        return list(value.elts)
    if isinstance(value, ast.Dict):
        return list(value.keys)
    return [value]
