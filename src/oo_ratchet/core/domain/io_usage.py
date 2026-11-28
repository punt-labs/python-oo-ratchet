"""File openers in a module: bare ``open`` calls and the openers of ``io``."""

from __future__ import annotations

import ast
from typing import ClassVar, Self, TypeGuard

from .builtin_open import BuiltinOpen


class IoUsage:
    """``io`` holds in-memory buffers (``StringIO``, ``BytesIO``) and file openers.

    An import of ``io`` is file IO unless every use of it is an attribute access
    to a known in-memory member (``io.StringIO``, ``io.BytesIO``,
    ``io.TextIOWrapper`` ...). ``io.open``, ``io.FileIO``, ``io.open_code``, an
    unknown attribute, ``getattr(io, ...)``, passing ``io`` on or aliasing it
    all count, and so does ``from io import`` of anything but an in-memory
    member. A dunder read on an expression that names ``io`` or an imported
    member (``io.StringIO.__mro__``) counts, and so does an ``import io`` in a
    module that calls ``globals``, ``vars`` or ``locals``. An unused
    ``import io`` does not.
    """

    MODULE: ClassVar[str] = "io"
    MEMORY: ClassVar[frozenset[str]] = frozenset(
        {
            "StringIO",
            "BytesIO",
            "TextIOWrapper",
            "BufferedReader",
            "BufferedWriter",
            "BufferedRandom",
            "BufferedRWPair",
            "IncrementalNewlineDecoder",
            "UnsupportedOperation",
            "BlockingIOError",
            "DEFAULT_BUFFER_SIZE",
            "SEEK_SET",
            "SEEK_CUR",
            "SEEK_END",
        }
    )
    _leaked: frozenset[str]
    _dunder: frozenset[str]

    def __new__(cls, tree: ast.Module) -> Self:
        self = super().__new__(cls)
        reflective = {"*"} if cls._reflects(tree) else set()
        self._leaked = cls._leaks(tree) | reflective
        self._dunder = cls._dunder_names(tree)
        return self

    @staticmethod
    def bare_opens(tree: ast.Module) -> list[ast.Call]:
        """Return the unbound bare ``open`` calls of ``tree``."""
        return BuiltinOpen(tree).calls()

    def counts(self, node: ast.Import | ast.ImportFrom, name: str) -> bool:
        """Return whether the IO import ``name`` made by ``node`` is file IO.

        Every IO name counts but ``io``, which counts when the module uses it for
        more than in-memory members.
        """
        if name != self.MODULE:
            return True
        if isinstance(node, ast.ImportFrom):
            return any(self._member_leaks(a, self._dunder) for a in node.names)
        unsafe = self._leaked | self._dunder
        return any(self._module_leaks(a, unsafe) for a in node.names)

    @classmethod
    def _member_leaks(cls, alias: ast.alias, dunder: frozenset[str]) -> bool:
        return alias.name not in cls.MEMORY or (alias.asname or alias.name) in dunder

    @classmethod
    def _module_leaks(cls, alias: ast.alias, unsafe: frozenset[str]) -> bool:
        if alias.name != cls.MODULE:
            return False
        return "*" in unsafe or (alias.asname or alias.name) in unsafe

    @staticmethod
    def _dunder_names(tree: ast.Module) -> frozenset[str]:
        """Return the names inside the object of a dunder attribute read."""
        return frozenset(
            m.id
            for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and n.attr.startswith("__")
            for m in ast.walk(n.value)
            if isinstance(m, ast.Name)
        )

    @staticmethod
    def _reflects(tree: ast.Module) -> bool:
        """Return whether the module calls ``globals``, ``vars`` or ``locals``."""
        return any(
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id in {"globals", "vars", "locals"}
            for n in ast.walk(tree)
        )

    @classmethod
    def _leaks(cls, tree: ast.Module) -> frozenset[str]:
        """Return the names read other than as ``<name>.<in-memory member>``."""
        safe = cls._members(tree)
        return frozenset(
            n.id for n in ast.walk(tree) if cls._is_read(n) and id(n) not in safe
        )

    @classmethod
    def _members(cls, tree: ast.Module) -> set[int]:
        """Return the ids of names that are the object of an in-memory member."""
        return {
            id(n.value)
            for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and cls._is_member(n)
        }

    @classmethod
    def _is_member(cls, node: ast.Attribute) -> bool:
        return node.attr in cls.MEMORY and isinstance(node.value, ast.Name)

    @staticmethod
    def _is_read(node: ast.AST) -> TypeGuard[ast.Name]:
        return isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
