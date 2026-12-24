"""AST-derived object-orientation metrics for a single Python module."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from oo_ratchet.core.domain.complexity import cyclomatic_complexity
from oo_ratchet.oo.class_kinds import ClassKinds
from oo_ratchet.oo.code_lines import CodeLines

_PLAIN = 5
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_DEFINITIONS = (ast.Import, ast.ImportFrom, ast.ClassDef, *_FUNCTIONS)
_TYPE_BASES = frozenset({"Protocol", "TypedDict"})


def module_metrics(source: str, tree: ast.Module) -> dict[str, float | int]:
    """Compute OO quality metrics for one module: return its full metric dict.

    ``tree`` is ``source`` parsed; ``source`` gives the code lines. The caller
    names the row: the module's path is not part of its scores.
    """
    return {
        "module_size": CodeLines(source, tree).count,
        "classes_per_module": ClassKinds(tree).count,
        "top_level_functions": _count_top_level_functions(tree),
        "top_level_statements": _count_top_level_statements(tree),
        "method_ratio": _method_ratio(tree),
        "class_to_func_ratio": _class_to_func_ratio(tree),
        "encapsulation_ratio": _encapsulation_ratio(tree),
        "avg_params": _avg_params(tree),
        "max_complexity": _max_complexity(tree),
        "complexity_excess": _complexity_excess(tree),
        "init_violations": _count_init(tree),
        "public_attr_violations": _count_public_attrs(tree),
        "future_annotations": _has_future_annotations(tree),
    }


def branchiest(tree: ast.Module, most: int = 3) -> list[tuple[str, int, int]]:
    """Return ``(name, line, complexity)`` of the functions above 5, worst first.

    At most ``most`` are returned; ties keep source order.
    """
    scored = [(f.name, f.lineno, cyclomatic_complexity(f)) for f in _functions(tree)]
    over = sorted((s for s in scored if s[2] > _PLAIN), key=lambda s: (-s[2], s[1]))
    return over[:most]


def _functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Return every ``def`` and ``async def`` of ``tree``, nested ones included."""
    return [node for node in ast.walk(tree) if isinstance(node, _FUNCTIONS)]


def _count_classes(tree: ast.Module) -> int:
    return sum(
        1
        for node in ast.iter_child_nodes(tree)
        if isinstance(node, ast.ClassDef) and not _is_type_definition(node)
    )


def _is_type_definition(node: ast.ClassDef) -> bool:
    return any(_base_name(base) in _TYPE_BASES for base in node.bases)


def _base_name(base: ast.expr) -> str:
    """Return the bare name of a base, ``Protocol`` for ``Protocol[T]``."""
    named = base.value if isinstance(base, ast.Subscript) else base
    return named.id if isinstance(named, ast.Name) else ""


def _count_top_level_functions(tree: ast.Module) -> int:
    return sum(1 for node in ast.iter_child_nodes(tree) if isinstance(node, _FUNCTIONS))


def _count_top_level_statements(tree: ast.Module) -> int:
    return sum(
        1
        for node in ast.iter_child_nodes(tree)
        if not isinstance(node, _DEFINITIONS) and not _is_docstring(node)
    )


def _is_docstring(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _count_methods(tree: ast.Module) -> int:
    classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
    return sum(
        1 for owner in classes for item in owner.body if isinstance(item, _FUNCTIONS)
    )


def _method_ratio(tree: ast.Module) -> float:
    methods = _count_methods(tree)
    top_funcs = _count_top_level_functions(tree)
    total = methods + top_funcs
    if total == 0:
        top_stmts = _count_top_level_statements(tree)
        return 0.0 if top_stmts > 5 else 1.0
    return round(methods / total, 3)


def _class_to_func_ratio(tree: ast.Module) -> float:
    classes = _count_classes(tree)
    funcs = _count_top_level_functions(tree)
    total = classes + funcs
    if total == 0:
        top_stmts = _count_top_level_statements(tree)
        return 0.0 if top_stmts > 5 else 1.0
    return round(classes / total, 3)


def _self_attr_names(tree: ast.Module) -> Iterator[str]:
    """Yield the attribute name of every ``self.<attr> = ...`` assignment."""
    for node in ast.walk(tree):
        for target in _targets(node):
            if isinstance(target, ast.Attribute) and _is_self(target.value):
                yield target.attr


def _targets(node: ast.AST) -> list[ast.expr]:
    """Return what an assignment statement assigns to; nothing for other nodes."""
    if isinstance(node, ast.Assign):
        return node.targets
    if isinstance(node, ast.AnnAssign):
        return [node.target]
    return []


def _is_self(value: ast.expr) -> bool:
    return isinstance(value, ast.Name) and value.id == "self"


def _encapsulation_ratio(tree: ast.Module) -> float:
    attrs = list(_self_attr_names(tree))
    if not attrs:
        return 1.0
    private = sum(1 for attr in attrs if attr.startswith("_"))
    return round(private / len(attrs), 3)


def _avg_params(tree: ast.Module) -> float:
    counts = [_param_count(function.args) for function in _functions(tree)]
    if not counts:
        return 0.0
    return round(sum(counts) / len(counts), 2)


def _param_count(args: ast.arguments) -> int:
    """Count the parameters of a signature, leaving out the receiver.

    The receiver is the first positional parameter, which lives in
    ``posonlyargs`` for a PEP-570 signature (``def m(self, x, /)``) and in
    ``args`` otherwise.
    """
    leading = args.posonlyargs or args.args
    receiver = bool(leading) and leading[0].arg in ("self", "cls")
    return len(args.args) + len(args.posonlyargs) + len(args.kwonlyargs) - int(receiver)


def _max_complexity(tree: ast.Module) -> int:
    return max(map(cyclomatic_complexity, _functions(tree)), default=0)


def _complexity_excess(tree: ast.Module) -> int:
    """Return the complexity the functions of ``tree`` hold above ``_PLAIN`` each.

    A function at or under ``_PLAIN`` adds nothing, so a trivial function
    added or removed leaves the score where it was; a mean would move.
    """
    return sum(max(0, cyclomatic_complexity(f) - _PLAIN) for f in _functions(tree))


def _has_dataclass_decorator(node: ast.ClassDef) -> bool:
    return any(_decorator_name(d) == "dataclass" for d in node.decorator_list)


def _decorator_name(decorator: ast.expr) -> str:
    """Return the last name of a decorator, called or not.

    ``dataclass``, ``dataclass(frozen=True)``, ``dataclasses.dataclass`` and
    ``dataclasses.dataclass(frozen=True)`` all give ``dataclass``.
    """
    named = decorator.func if isinstance(decorator, ast.Call) else decorator
    if isinstance(named, ast.Attribute):
        return named.attr
    return named.id if isinstance(named, ast.Name) else ""


def _plain_classes(tree: ast.Module) -> list[ast.ClassDef]:
    """Return the classes of ``tree`` that are not dataclasses."""
    classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
    return [owner for owner in classes if not _has_dataclass_decorator(owner)]


def _count_init(tree: ast.Module) -> int:
    return sum(
        1
        for owner in _plain_classes(tree)
        for item in owner.body
        if isinstance(item, ast.FunctionDef) and item.name == "__init__"
    )


def _count_public_attrs(tree: ast.Module) -> int:
    return sum(1 for attr in _self_attr_names(tree) if not attr.startswith("_"))


def _future_imports(tree: ast.Module) -> list[ast.ImportFrom]:
    statements = [node for node in tree.body if isinstance(node, ast.ImportFrom)]
    return [node for node in statements if node.module == "__future__"]


def _has_future_annotations(tree: ast.Module) -> int:
    names = [alias.name for node in _future_imports(tree) for alias in node.names]
    return int("annotations" in names)
