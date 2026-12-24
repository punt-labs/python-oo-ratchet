"""Import-based IO dependencies, unbound bare open calls and Path file IO."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from typing import ClassVar, Self, TypeGuard

from oo_ratchet.core.domain.builtin_open import builtin_open_calls

from .findings import Finding, Rules
from .modules import Module
from .path_calls import path_calls
from .targets import ImportTargets

_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


class _IoUsage:
    """``io`` holds in-memory buffers (``StringIO``, ``BytesIO``) and file openers.

    An import of ``io`` is file IO unless every use of it is an attribute access
    to a known in-memory member (``io.StringIO``, ``io.BytesIO``,
    ``io.TextIOWrapper`` ...). ``io.open``, ``io.FileIO``, ``io.open_code``, an
    unknown attribute, ``getattr(io, ...)``, passing ``io`` on or aliasing it
    all count, and so does ``from io import`` of anything but an in-memory
    member. A dunder read on an expression that names ``io`` or an imported
    member (``io.StringIO.__mro__``) counts, except ``__init__`` and ``__new__``
    of a member, and so does an ``import io`` in a module that calls
    ``globals()``, or ``locals()`` or ``vars()`` with no argument at module level
    or in a function that imports ``io``. An unused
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
        """Scan ``tree`` for the names that reach an ``io`` file opener."""
        self = super().__new__(cls)
        reflective: set[str] = {"*"} if cls._reflects(tree) else set()
        self._leaked = cls._leaks(tree) | reflective
        self._dunder = cls._dunder_names(tree)
        return self

    @staticmethod
    def bare_opens(tree: ast.Module) -> list[ast.Call]:
        """Return the unbound bare ``open`` calls of ``tree``."""
        return builtin_open_calls(tree)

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

    @classmethod
    def _dunder_names(cls, tree: ast.Module) -> frozenset[str]:
        """Return the names inside the object of a dunder attribute read.

        ``<io member>.__init__`` and ``.__new__`` are construction, not a leak.
        """
        return frozenset(
            m.id
            for n in cls._dunder_reads(tree)
            for m in ast.walk(n.value)
            if isinstance(m, ast.Name)
        )

    @classmethod
    def _dunder_reads(cls, tree: ast.Module) -> list[ast.Attribute]:
        return [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and cls._is_leaking_dunder(n)
        ]

    @classmethod
    def _is_leaking_dunder(cls, node: ast.Attribute) -> bool:
        return node.attr.startswith("__") and not cls._constructs(node)

    @classmethod
    def _constructs(cls, node: ast.Attribute) -> bool:
        """Return whether ``node`` is ``<member>.__init__`` or ``.__new__``."""
        base = node.value
        named = isinstance(base, ast.Name) and base.id in cls.MEMORY
        return node.attr in {"__init__", "__new__"} and (
            named or (isinstance(base, ast.Attribute) and cls._is_member(base))
        )

    @classmethod
    def _reflects(cls, tree: ast.Module) -> bool:
        """Return whether a namespace call can reach a module-level ``io`` name.

        ``globals()`` always can. ``locals()`` and ``vars()`` with no argument
        can at module level, or inside a function that itself imports ``io``.
        """
        lazy = cls._lazy_annotations(tree)
        return any(
            cls._reflective(call, reaches=reaches)
            for call, reaches in cls._visit(tree, reaches=True, lazy=lazy)
        )

    @staticmethod
    def _lazy_annotations(tree: ast.Module) -> bool:
        """Return whether ``from __future__ import annotations`` is in force."""
        return any(
            isinstance(n, ast.ImportFrom)
            and n.module == "__future__"
            and any(a.name == "annotations" for a in n.names)
            for n in tree.body
        )

    @classmethod
    def _visit(
        cls, node: ast.AST, *, reaches: bool, lazy: bool
    ) -> Iterator[tuple[ast.Call, bool]]:
        """Yield each call with whether its scope can see a module-level name."""
        if isinstance(node, _SCOPES):
            yield from cls._scope(node, reaches=reaches, lazy=lazy)
            return
        if isinstance(node, ast.Call):
            yield node, reaches
        for child in ast.iter_child_nodes(node):
            yield from cls._visit(child, reaches=reaches, lazy=lazy)

    @classmethod
    def _scope(
        cls, scope: ast.AST, *, reaches: bool, lazy: bool
    ) -> Iterator[tuple[ast.Call, bool]]:
        """Visit what the enclosing scope evaluates, then the scope's own body."""
        inner = cls._imports_io(scope)
        for part in cls._outer_parts(scope, lazy=lazy):
            yield from cls._visit(part, reaches=reaches, lazy=lazy)
        for part in cls._body_parts(scope):
            yield from cls._visit(part, reaches=inner, lazy=lazy)

    @staticmethod
    def _body_parts(scope: ast.AST) -> list[ast.AST]:
        if isinstance(scope, ast.Lambda):
            return [scope.body]
        return list(getattr(scope, "body", []))

    @classmethod
    def _outer_parts(cls, scope: ast.AST, *, lazy: bool) -> list[ast.AST]:
        """Return the parts of a def, lambda or class run in the enclosing scope."""
        if isinstance(scope, ast.ClassDef):
            return [*scope.decorator_list, *scope.bases, *scope.keywords]
        if isinstance(scope, ast.Lambda):
            return cls._defaults(scope.args)
        if not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return []
        parts = [*scope.decorator_list, *cls._defaults(scope.args)]
        return parts if lazy else [*parts, *cls._annotations(scope)]

    @staticmethod
    def _defaults(args: ast.arguments) -> list[ast.AST]:
        return [*args.defaults, *(d for d in args.kw_defaults if d is not None)]

    @staticmethod
    def _annotations(scope: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.AST]:
        args = scope.args
        every = [*args.posonlyargs, *args.args, *args.kwonlyargs]
        every += [a for a in (args.vararg, args.kwarg) if a is not None]
        found = [a.annotation for a in every] + [scope.returns]
        return [n for n in found if n is not None]

    @staticmethod
    def _reflective(call: ast.Call, *, reaches: bool) -> bool:
        if not isinstance(call.func, ast.Name):
            return False
        if call.func.id == "globals":
            return True
        bare = not call.args and not call.keywords
        return call.func.id in {"locals", "vars"} and bare and reaches

    @classmethod
    def _imports_io(cls, scope: ast.AST) -> bool:
        return any(
            isinstance(n, ast.Import) and any(a.name == cls.MODULE for a in n.names)
            for n in ast.walk(scope)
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


class DomainIO:
    """Keep domain modules independent of IO libraries.

    Every IO library import counts, except ``io``: it is reported unless every
    use of it is an in-memory member (``io.StringIO``, ``io.BytesIO`` ...), so
    ``io.open``, ``io.FileIO``, ``getattr(io, ...)``, aliasing and any
    ``from io import`` of a non-member are reported.
    """

    IO: ClassVar[tuple[str, ...]] = (
        "subprocess",
        "socket",
        "shutil",
        "json",
        "sqlite3",
        "httpx",
        "httpx2",
        "requests",
        "urllib.request",
        "typer",
        "rich",
        "mcp",
        "fastmcp",
        "logging.handlers",
        "os",
        "os.path",
        "pathlib",
        "io",
        "_io",
        "tempfile",
        "glob",
    )
    PATHLIB: ClassVar[str] = "pathlib"
    _module: Module

    def __new__(cls, module: Module) -> Self:
        """Wrap the ``module`` whose IO use is reported."""
        self = super().__new__(cls)
        self._module = module
        return self

    def findings(self) -> list[Finding]:
        """Return one finding per IO import, bare unbound open and Path IO call."""
        out = [self._finding(node, name) for node, name in self._imports()]
        out.extend(
            self._finding(node, "open") for node in self._opens(self._module.tree)
        )
        out.extend(
            self._finding(node, self.PATHLIB)
            for node in self._path_calls(self._module.tree)
        )
        return out

    def targets(self) -> list[str]:
        """Return the sorted distinct IO targets.

        A bare ``open`` is ``builtins.open``; a file-system method on a ``Path``
        object is ``pathlib``, the module an import of it would be keyed by.
        """
        names = {name for _, name in self._imports()}
        if self._opens(self._module.tree):
            names.add("builtins.open")
        if self._path_calls(self._module.tree):
            names.add(self.PATHLIB)
        return sorted(names)

    @staticmethod
    def _path_calls(tree: ast.Module) -> list[ast.Call]:
        """Return the file-system calls on ``Path`` objects outside TYPE_CHECKING."""
        type_only = ImportTargets.type_only(tree)
        return [call for call in path_calls(tree) if id(call) not in type_only]

    @staticmethod
    def _opens(tree: ast.Module) -> list[ast.Call]:
        """Return the bare unbound ``open`` calls outside TYPE_CHECKING."""
        type_only = ImportTargets.type_only(tree)
        return [call for call in _IoUsage.bare_opens(tree) if id(call) not in type_only]

    def _imports(self) -> list[tuple[ast.stmt, str]]:
        type_only = ImportTargets.type_only(self._module.tree)
        usage = _IoUsage(self._module.tree)
        return [
            (node, name)
            for node in ast.walk(self._module.tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            and id(node) not in type_only
            for name in self._io_names(node, usage)
        ]

    @classmethod
    def _io_names(cls, node: ast.Import | ast.ImportFrom, usage: _IoUsage) -> list[str]:
        return [
            name
            for name in dict.fromkeys(cls._imported(node))
            if cls._is_io(name) and usage.counts(node, name)
        ]

    @classmethod
    def _imported(cls, node: ast.Import | ast.ImportFrom) -> list[str]:
        if isinstance(node, ast.Import):
            return [alias.name for alias in node.names]
        return cls._from_names(node)

    @classmethod
    def _from_names(cls, node: ast.ImportFrom) -> list[str]:
        if node.level:
            return []
        base = node.module or ""
        if cls._is_io(base):
            return [base]
        return [f"{base}.{alias.name}" for alias in node.names]

    @classmethod
    def is_io(cls, name: str) -> bool:
        """Return whether the dotted module ``name`` is, or is inside, an IO module."""
        return cls._is_io(name)

    @classmethod
    def _is_io(cls, name: str) -> bool:
        return any(name == io or name.startswith(io + ".") for io in cls.IO)

    def _finding(self, node: ast.stmt | ast.expr, symbol: str) -> Finding:
        return self._module.finding(
            Rules.DOMAIN_IO,
            Finding.Site(node.lineno, symbol),
            "domain module depends on IO; use an injected port",
        )
