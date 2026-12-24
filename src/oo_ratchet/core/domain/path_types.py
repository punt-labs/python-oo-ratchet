"""Which names and expressions of a module are ``pathlib.Path`` objects."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from typing import ClassVar, Self


class PathTypes:
    """Syntactic evidence that a name, attribute or expression is a ``Path``.

    The evidence is whole-module and name-based, like ``builtin_open_calls``: a name
    counts as a path when it is annotated ``Path`` (a parameter, a variable, a
    class attribute or ``self.x``) or assigned a path expression anywhere in the
    module. A path expression is a call of ``Path`` (or ``pathlib.Path``), a
    ``/`` join with a path, a path's ``parent``, or a path method that returns a
    path. ``Path`` is the class imported from ``pathlib``, whether or not the
    import is under ``TYPE_CHECKING``.
    """

    DERIVING: ClassVar[frozenset[str]] = frozenset(
        {
            "with_name",
            "with_suffix",
            "with_stem",
            "joinpath",
            "relative_to",
            "resolve",
            "absolute",
            "expanduser",
            "readlink",
        }
    )
    OWNERS: ClassVar[frozenset[str]] = frozenset({"self", "cls"})
    _classes: set[str]
    _modules: set[str]
    _names: set[str]
    _attrs: set[str]

    def __new__(cls, tree: ast.Module) -> Self:
        """Collect the names in ``tree`` that bind ``pathlib.Path`` or its instances."""
        self = super().__new__(cls)
        self._classes = set()
        self._modules = set()
        self._names = set()
        self._attrs = set()
        self._imports(tree)
        self._annotated(tree)
        self._assigned(tree)
        return self

    def has_path_class(self) -> bool:
        """Return whether the module names ``pathlib.Path`` at all."""
        return bool(self._classes or self._modules)

    def is_class(self, node: ast.expr) -> bool:
        """Return whether ``node`` is the ``Path`` class itself."""
        return _is_class(node, self._classes, self._modules)

    def is_path(self, node: ast.expr) -> bool:
        """Return whether ``node`` is evidenced to be a ``Path`` object."""
        if isinstance(node, ast.Name):
            return node.id in self._names
        if isinstance(node, ast.Attribute):
            return self._attribute(node)
        if isinstance(node, ast.Call):
            return self._call(node)
        if isinstance(node, ast.BinOp):
            return isinstance(node.op, ast.Div) and (
                self.is_path(node.left) or self.is_path(node.right)
            )
        return False

    def _attribute(self, node: ast.Attribute) -> bool:
        if node.attr == "parent" and self.is_path(node.value):
            return True
        receiver = node.value
        return (
            isinstance(receiver, ast.Name)
            and receiver.id in self.OWNERS
            and node.attr in self._attrs
        )

    def _call(self, node: ast.Call) -> bool:
        if _is_class(node.func, self._classes, self._modules):
            return True
        func = node.func
        return (
            isinstance(func, ast.Attribute)
            and func.attr in self.DERIVING
            and self.is_path(func.value)
        )

    def _imports(self, tree: ast.Module) -> None:
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "pathlib":
                self._classes.update(self._bound(node, "Path"))
            elif isinstance(node, ast.Import):
                self._modules.update(self._bound(node, "pathlib"))

    @staticmethod
    def _bound(node: ast.Import | ast.ImportFrom, name: str) -> list[str]:
        return [a.asname or a.name for a in node.names if a.name == name]

    def _annotated(self, tree: ast.Module) -> None:
        classes, modules = self._classes, self._modules
        for node in ast.walk(tree):
            if isinstance(node, ast.arg) and _annotates(
                node.annotation, classes, modules
            ):
                self._names.add(node.arg)
            elif isinstance(node, ast.AnnAssign) and _annotates(
                node.annotation, classes, modules
            ):
                self._bind(node.target)

    def _assigned(self, tree: ast.Module) -> None:
        pairs = list(self._assignments(tree))
        while True:
            before = (len(self._names), len(self._attrs))
            for targets, value in pairs:
                if self.is_path(value):
                    for target in targets:
                        self._bind(target)
            if (len(self._names), len(self._attrs)) == before:
                return

    @staticmethod
    def _assignments(tree: ast.Module) -> Iterator[tuple[list[ast.expr], ast.expr]]:
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                yield node.targets, node.value
            elif isinstance(node, ast.AnnAssign | ast.NamedExpr) and node.value:
                yield [node.target], node.value

    def _bind(self, target: ast.expr) -> None:
        if isinstance(target, ast.Name):
            self._names.add(target.id)
            self._attrs.add(target.id)
        elif isinstance(target, ast.Attribute):
            self._attrs.add(target.attr)


def _is_class(node: ast.expr, classes: set[str], modules: set[str]) -> bool:
    """Return whether ``node`` names ``Path`` through one of the import aliases."""
    if isinstance(node, ast.Name):
        return node.id in classes
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "Path"
        and isinstance(node.value, ast.Name)
        and node.value.id in modules
    )


def _annotates(node: ast.expr | None, classes: set[str], modules: set[str]) -> bool:
    """Return whether the annotation ``node`` declares a ``Path``."""
    if node is None:
        return False
    if _is_class(node, classes, modules):
        return True
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) and _string(node.value, classes, modules)
    return _compound(node, classes, modules)


def _compound(node: ast.expr, classes: set[str], modules: set[str]) -> bool:
    """Return whether a union, ``Optional`` or tuple annotation holds a ``Path``."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _annotates(node.left, classes, modules) or _annotates(
            node.right, classes, modules
        )
    if isinstance(node, ast.Subscript) and _optional(node.value):
        return _annotates(node.slice, classes, modules)
    if isinstance(node, ast.Tuple):
        return any(_annotates(elt, classes, modules) for elt in node.elts)
    return False


def _optional(node: ast.expr) -> bool:
    """Return whether ``node`` names ``Optional`` or ``Union``."""
    name = node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")
    return name in {"Optional", "Union"}


def _string(text: str, classes: set[str], modules: set[str]) -> bool:
    """Return whether a quoted annotation declares a ``Path``."""
    try:
        return _annotates(ast.parse(text, mode="eval").body, classes, modules)
    except SyntaxError:
        return False
