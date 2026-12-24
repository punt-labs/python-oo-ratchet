"""AST-derived object-orientation metrics for a single Python module."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from oo_ratchet.core.domain.complexity import cyclomatic_complexity
from oo_ratchet.oo.class_kinds import ClassKinds
from oo_ratchet.oo.code_lines import CodeLines

_CONSTRUCTORS = ("__new__", "__init__")


def module_metrics(path: str, source: str) -> dict[str, float | int | str]:
    """Compute OO quality metrics for one module: return its full metric dict.

    Parse ``source`` and count its code lines.

    Raises:
        SyntaxError: ``source`` is not valid Python.
    """
    tree = ast.parse(source, filename=path)
    return {
        "file": path,
        "module_size": CodeLines(source, tree).count,
        "classes_per_module": ClassKinds(tree).count,
        "top_level_functions": _count_top_level_functions(tree),
        "top_level_statements": _count_top_level_statements(tree),
        "method_ratio": _method_ratio(tree),
        "class_to_func_ratio": _class_to_func_ratio(tree),
        "encapsulation_ratio": _encapsulation_ratio(tree),
        "avg_params": _avg_params(tree),
        "max_complexity": _max_complexity(tree),
        "avg_complexity": _avg_complexity(tree),
        "init_violations": _count_init(tree),
        "public_attr_violations": _count_public_attrs(tree),
        "future_annotations": _has_future_annotations(tree),
    }


def _count_classes(tree: ast.Module) -> int:
    return sum(
        1
        for node in ast.iter_child_nodes(tree)
        if isinstance(node, ast.ClassDef) and not _is_type_definition(node)
    )


def _is_type_definition(node: ast.ClassDef) -> bool:
    type_bases = {"Protocol", "TypedDict"}
    for base in node.bases:
        if isinstance(base, ast.Name) and base.id in type_bases:
            return True
        if (
            isinstance(base, ast.Subscript)
            and isinstance(base.value, ast.Name)
            and base.value.id in type_bases
        ):
            return True
    return False


def _count_top_level_functions(tree: ast.Module) -> int:
    return sum(
        1
        for node in ast.iter_child_nodes(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )


def _count_top_level_statements(tree: ast.Module) -> int:
    skip_types = (
        ast.Import,
        ast.ImportFrom,
        ast.ClassDef,
        ast.FunctionDef,
        ast.AsyncFunctionDef,
    )
    count = 0
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, skip_types):
            continue
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            continue
        count += 1
    return count


def _count_methods(tree: ast.Module) -> int:
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in ast.iter_child_nodes(node):
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    count += 1
    return count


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
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        for target in targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "self"
            ):
                yield target.attr


def _encapsulation_ratio(tree: ast.Module) -> float:
    attrs = list(_self_attr_names(tree))
    if not attrs:
        return 1.0
    private = sum(1 for attr in attrs if attr.startswith("_"))
    return round(private / len(attrs), 3)


def _avg_params(tree: ast.Module) -> float:
    counts: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        args = node.args
        param_count = len(args.args) + len(args.posonlyargs) + len(args.kwonlyargs)
        # The receiver is the first positional parameter, which lives in
        # posonlyargs for a PEP-570 signature (`def m(self, x, /)`) and in
        # args otherwise. Subtract it in both cases.
        leading = args.posonlyargs or args.args
        if leading and leading[0].arg in ("self", "cls"):
            param_count -= 1
        counts.append(param_count)
    if not counts:
        return 0.0
    return round(sum(counts) / len(counts), 2)


def _max_complexity(tree: ast.Module) -> int:
    max_cc = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            cc = cyclomatic_complexity(node)
            max_cc = max(max_cc, cc)
    return max_cc


def _avg_complexity(tree: ast.Module) -> float:
    """Return the mean complexity of the functions ``_counted`` counts."""
    built = _constructors(tree)
    nodes = ast.walk(tree)
    complexities = [c for n in nodes if (c := _counted(n, constructor=id(n) in built))]
    if not complexities:
        return 0.0
    return round(sum(complexities) / len(complexities), 2)


def _constructors(tree: ast.Module) -> set[int]:
    """Return the ``__new__`` and ``__init__`` methods written in a class body."""
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    methods = [m for c in classes for m in c.body]
    return {id(m) for m in methods if getattr(m, "name", "") in _CONSTRUCTORS}


def _counted(node: ast.AST, *, constructor: bool) -> int:
    """Return the complexity ``node`` adds to the average, or 0 for none.

    A node that is not a function adds none. Neither does a constructor, a
    ``__new__`` or ``__init__`` in a class body, of complexity 1: one with
    no branch, such as one that only stores its arguments. Counting it
    would give a class a lower average than the same logic written as a
    function.
    """
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return 0
    complexity = cyclomatic_complexity(node)
    return 0 if constructor and complexity == 1 else complexity


def _has_dataclass_decorator(node: ast.ClassDef) -> bool:
    for d in node.decorator_list:
        if isinstance(d, ast.Name) and d.id == "dataclass":
            return True
        if (
            isinstance(d, ast.Call)
            and isinstance(d.func, ast.Name)
            and d.func.id == "dataclass"
        ):
            return True
        if isinstance(d, ast.Attribute) and d.attr == "dataclass":
            return True
    return False


def _count_init(tree: ast.Module) -> int:
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        if _has_dataclass_decorator(node):
            continue
        for item in ast.iter_child_nodes(node):
            if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                count += 1
    return count


def _count_public_attrs(tree: ast.Module) -> int:
    return sum(1 for attr in _self_attr_names(tree) if not attr.startswith("_"))


def _has_future_annotations(tree: ast.Module) -> int:
    for node in ast.iter_child_nodes(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and node.module == "__future__"
            and any(alias.name == "annotations" for alias in node.names)
        ):
            return 1
    return 0
