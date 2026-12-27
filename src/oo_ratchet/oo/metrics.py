"""AST-derived object-orientation metrics for a single Python module."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from typing import ClassVar, Self

from oo_ratchet.core.domain.code_lines import code_lines
from oo_ratchet.core.domain.complexity import cyclomatic_complexity

_PLAIN = 5
_SPAN = 100
"""The code lines one allowance of complexity excess covers."""
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_DEFINITIONS = (ast.Import, ast.ImportFrom, ast.ClassDef, *_FUNCTIONS)
_TYPE_BASES = frozenset({"Protocol", "TypedDict"})


class _ClassKinds:
    """Count a module's top-level classes, leaving out value and type shapes.

    Exceptions, enums, dataclasses, ``Protocol``s and ``TypedDict``s do not
    count: they are declarations that sit beside the module's real class
    rather than extra responsibilities.
    """

    _TYPE_BASES: ClassVar[frozenset[str]] = frozenset({"Protocol", "TypedDict"})
    _ENUM_BASES: ClassVar[frozenset[str]] = frozenset(
        {"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "ReprEnum"}
    )
    _EXCEPTION_BASES: ClassVar[frozenset[str]] = frozenset(
        {"Exception", "BaseException"}
    )
    _EXCEPTION_SUFFIXES: ClassVar[tuple[str, ...]] = ("Error", "Exception", "Warning")

    _inheritable: set[str]
    _count: int

    def __new__(cls, tree: ast.Module) -> Self:
        """Classify the top-level classes of ``tree``."""
        self = super().__new__(cls)
        self._inheritable = set()
        self._count = 0
        for node in ast.iter_child_nodes(tree):
            if isinstance(node, ast.ClassDef):
                self._classify(node)
        return self

    @property
    def count(self) -> int:
        """Return how many top-level classes count toward the cap."""
        return self._count

    def _classify(self, node: ast.ClassDef) -> None:
        bases = [self._base_name(b) for b in node.bases]
        if any(self._is_inheritable_base(b) for b in bases):
            # Subclasses of a local exception or enum are exceptions/enums too;
            # a class implementing a local Protocol is a real class.
            self._inheritable.add(node.name)
        elif not (
            any(b in self._TYPE_BASES for b in bases)
            or any(self._is_dataclass_decorator(d) for d in node.decorator_list)
        ):
            self._count += 1

    def _is_inheritable_base(self, name: str | None) -> bool:
        if name is None:
            return False
        return (
            name in self._inheritable
            or name in self._ENUM_BASES
            or name in self._EXCEPTION_BASES
            or name.endswith(self._EXCEPTION_SUFFIXES)
        )

    @classmethod
    def _is_dataclass_decorator(cls, node: ast.expr) -> bool:
        target = node.func if isinstance(node, ast.Call) else node
        return cls._base_name(target) == "dataclass"

    @staticmethod
    def _base_name(node: ast.expr) -> str | None:
        if isinstance(node, ast.Subscript):
            node = node.value
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return None


def module_metrics(source: str, tree: ast.Module) -> dict[str, float | int]:
    """Compute OO quality metrics for one module: return its full metric dict.

    ``tree`` is ``source`` parsed; ``source`` gives the code lines. The caller
    names the row: the module's path is not part of its scores.
    """
    lines = code_lines(source, tree)
    return {
        "module_size": lines,
        "classes_per_module": _ClassKinds(tree).count,
        "top_level_functions": _count_top_level_functions(tree),
        "top_level_statements": _count_top_level_statements(tree),
        "method_ratio": _method_ratio(tree),
        "class_to_func_ratio": _class_to_func_ratio(tree),
        "encapsulation_ratio": _encapsulation_ratio(tree),
        "avg_params": _avg_params(tree),
        "max_params": _max_params(tree),
        "max_complexity": _max_complexity(tree),
        "complexity_excess": excess_per_span(complexity_excess(tree), lines),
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


def _max_params(tree: ast.Module) -> int:
    """Return the parameters of the longest signature, 0 without a function."""
    return max((_param_count(f.args) for f in _functions(tree)), default=0)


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


def complexity_excess(tree: ast.Module) -> int:
    """Return the complexity the functions of ``tree`` hold above ``_PLAIN`` each.

    A function at or under ``_PLAIN`` adds nothing, so a trivial function
    added or removed leaves the score where it was; a mean would move.
    """
    return sum(max(0, cyclomatic_complexity(f) - _PLAIN) for f in _functions(tree))


def excess_per_span(excess: int, lines: int) -> float | int:
    """Return ``excess`` for each 100 code lines of a module ``lines`` long.

    A module of 100 lines or fewer counts as 100, so its score is the plain
    sum. A longer one holds more functions, and the same sum over more lines
    is less dense: 10 over 200 lines scores 5, as 5 over 100 does.
    """
    if lines <= _SPAN:
        return excess
    return round(excess * _SPAN / lines, 2)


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
