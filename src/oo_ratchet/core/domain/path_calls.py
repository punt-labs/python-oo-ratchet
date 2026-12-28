"""File IO done through methods of ``pathlib.Path`` objects."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from typing import ClassVar, Self

from .quoted import expression_in

_METHODS: frozenset[str] = frozenset(
    {
        "read_text",
        "read_bytes",
        "write_text",
        "write_bytes",
        "open",
        "iterdir",
        "glob",
        "rglob",
        "walk",
        "exists",
        "is_file",
        "is_dir",
        "is_symlink",
        "is_junction",
        "is_mount",
        "is_socket",
        "is_fifo",
        "is_block_device",
        "is_char_device",
        "stat",
        "lstat",
        "owner",
        "group",
        "samefile",
        "mkdir",
        "rmdir",
        "unlink",
        "rename",
        "replace",
        "touch",
        "chmod",
        "lchmod",
        "symlink_to",
        "hardlink_to",
        "readlink",
        "resolve",
        "expanduser",
    }
)
_CLASS_METHODS: frozenset[str] = frozenset({"cwd", "home"})


class _PathAliases:
    """The names a module imports ``pathlib.Path`` and ``pathlib`` under."""

    _classes: set[str]
    _modules: set[str]

    def __new__(cls, tree: ast.Module) -> Self:
        """Collect the aliases every import in ``tree`` binds."""
        self = super().__new__(cls)
        self._classes = set()
        self._modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "pathlib":
                self._classes.update(self._bound(node, "Path"))
            elif isinstance(node, ast.Import):
                self._modules.update(self._bound(node, "pathlib"))
        return self

    @staticmethod
    def _bound(node: ast.Import | ast.ImportFrom, name: str) -> list[str]:
        return [a.asname or a.name for a in node.names if a.name == name]

    def found(self) -> bool:
        """Return whether the module names ``pathlib.Path`` at all."""
        return bool(self._classes or self._modules)

    def is_class(self, node: ast.expr) -> bool:
        """Return whether ``node`` names ``Path`` through one of the aliases."""
        if isinstance(node, ast.Name):
            return node.id in self._classes
        return (
            isinstance(node, ast.Attribute)
            and node.attr == "Path"
            and isinstance(node.value, ast.Name)
            and node.value.id in self._modules
        )

    def annotates(self, node: ast.expr | None) -> bool:
        """Return whether the annotation ``node`` declares a ``Path``."""
        if node is None:
            return False
        if self.is_class(node):
            return True
        return any(self.annotates(part) for part in _parts(node))


class _PathTypes:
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
    _aliases: _PathAliases
    _names: set[str]
    _attrs: set[str]

    def __new__(cls, tree: ast.Module) -> Self:
        """Collect the names in ``tree`` that bind ``pathlib.Path`` or its instances."""
        self = super().__new__(cls)
        self._aliases = _PathAliases(tree)
        self._names = set()
        self._attrs = set()
        self._annotated(tree)
        self._assigned(tree)
        return self

    def has_path_class(self) -> bool:
        """Return whether the module names ``pathlib.Path`` at all."""
        return self._aliases.found()

    def is_class(self, node: ast.expr) -> bool:
        """Return whether ``node`` is the ``Path`` class itself."""
        return self._aliases.is_class(node)

    def is_path(self, node: ast.expr) -> bool:
        """Return whether ``node`` is evidenced to be a ``Path`` object."""
        if isinstance(node, ast.Name):
            return node.id in self._names
        if isinstance(node, ast.Attribute):
            return self._attribute(node)
        if isinstance(node, ast.Call):
            return self._call(node)
        if isinstance(node, ast.BinOp):
            return self._join(node)
        return False

    def _join(self, node: ast.BinOp) -> bool:
        return isinstance(node.op, ast.Div) and (
            self.is_path(node.left) or self.is_path(node.right)
        )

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
        if self.is_class(node.func):
            return True
        func = node.func
        return (
            isinstance(func, ast.Attribute)
            and func.attr in self.DERIVING
            and self.is_path(func.value)
        )

    def _annotated(self, tree: ast.Module) -> None:
        annotates = self._aliases.annotates
        for node in ast.walk(tree):
            if isinstance(node, ast.arg) and annotates(node.annotation):
                self._names.add(node.arg)
            elif isinstance(node, ast.AnnAssign) and annotates(node.annotation):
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


def _parts(node: ast.expr) -> list[ast.expr]:
    """Return what a quoted, union, ``Optional`` or tuple annotation holds."""
    if isinstance(node, ast.Constant):
        return _quoted(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return [node.left, node.right]
    if isinstance(node, ast.Subscript) and _optional(node.value):
        return [node.slice]
    return node.elts if isinstance(node, ast.Tuple) else []


def _optional(node: ast.expr) -> bool:
    """Return whether ``node`` names ``Optional`` or ``Union``."""
    name = node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")
    return name in {"Optional", "Union"}


def _quoted(value: object) -> list[ast.expr]:
    """Return the expression a quoted annotation spells, if it is one."""
    if not isinstance(value, str):
        return []
    body = expression_in(value)
    return [] if body is None else [body]


def path_calls(tree: ast.Module) -> list[ast.Call]:
    """Return the file-system calls on path objects in ``tree``, in source order.

    These are the calls in a module that touch the file system through a
    ``Path``. A call counts when its receiver is evidenced to be a ``Path`` (see
    ``_PathTypes``, which indexes how ``tree`` names ``pathlib.Path`` and its
    instances) and the method reads, writes, lists or inspects the file
    system, or when it is ``Path.cwd()`` or ``Path.home()``. A method of an
    object with no path evidence never counts, whatever it is called.
    """
    types = _PathTypes(tree)
    if not types.has_path_class():
        return []
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _is_io(node, types)
    ]


def _is_io(node: ast.Call, types: _PathTypes) -> bool:
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    if types.is_class(func.value):
        return func.attr in _CLASS_METHODS
    return func.attr in _METHODS and types.is_path(func.value)
