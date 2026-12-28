"""Parsed modules of one package tree, indexed for the design rules."""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from .cochange import CoChanges
from .code_lines import Definition, code_lines, definition_code_lines
from .findings import Finding, Rules
from .parsing import parse_module
from .shape import ClassShape
from .smallclasses import package_of

if TYPE_CHECKING:
    from pathlib import Path

    from .modulesource import ModuleSource


def _is_script_part(stmt: ast.stmt) -> bool:
    """Return whether ``stmt`` is an ``if __name__ == "__main__":`` block."""
    held = list(ast.walk(stmt.test)) if isinstance(stmt, ast.If) else []
    words = {n.id for n in held if isinstance(n, ast.Name)}
    words |= {str(n.value) for n in held if isinstance(n, ast.Constant)}
    return words >= {"__name__", "__main__"}


@dataclass(frozen=True, slots=True)
class Module:
    """One parsed source file and the classes it defines at top level."""

    key: str
    path: Path
    tree: ast.Module
    classes: dict[str, ClassShape]
    import_key: str
    """The logical import spelling, even for a shadowed file."""
    text: str

    @property
    def is_package(self) -> bool:
        """Return whether the file is a package ``__init__``."""
        return self.path.name == "__init__.py"

    @property
    def is_only_imported(self) -> bool:
        """Return whether the file is no package ``__init__`` and no script."""
        special = self.is_package or self.path.name == "__main__.py"
        return not (special or any(map(_is_script_part, self.tree.body)))

    @property
    def package(self) -> str:
        """Return the dotted package the file is in, its own for an ``__init__``."""
        named = self.is_package and not self.key.startswith("/")
        return self.key if named else package_of(self.key)

    def finding(self, rule: Rules, site: Finding.Site, detail: str) -> Finding:
        """Return a ``rule`` finding at ``site`` of this file."""
        return Finding.at(rule, self.path, site, detail)

    def import_froms(self) -> list[ast.ImportFrom]:
        """Return every ``from ... import`` statement, wherever it sits."""
        return [n for n in ast.walk(self.tree) if isinstance(n, ast.ImportFrom)]

    def code_lines(self) -> int:
        """Return how many lines of the file carry code."""
        return code_lines(self.text, self.tree)

    def definition_lines(self, node: Definition) -> int:
        """Return how many lines of ``node``, a class or function, carry code."""
        return definition_code_lines(self.text, self.tree, node)

    def used_inside(self) -> set[str]:
        """Return the classes of the module it names outside their own bodies."""
        return {
            node.id
            for stmt in self.tree.body
            for node in ast.walk(stmt)
            if isinstance(node, ast.Name)
            and node.id in self.classes
            and not (isinstance(stmt, ast.ClassDef) and stmt.name == node.id)
        }

    def climbing(self, depth: int) -> list[tuple[str, str]]:
        """Return ``(path:line, target)`` for each relative import above ``depth``.

        The target is the import's dots and module, for example ``...pkg.mod``.
        """
        return [
            (f"{self.path}:{n.lineno}", "." * n.level + (n.module or ""))
            for n in ast.walk(self.tree)
            if isinstance(n, ast.ImportFrom) and n.level > depth
        ]

    def package_parts(self) -> list[str]:
        """Return the dotted parts of the package this file sits in, from its key."""
        if self.import_key == "__init__":
            return []
        parts = self.import_key.split(".")
        return parts if self.path.name == "__init__.py" else parts[:-1]

    def reexport(self, name: str) -> tuple[ast.ImportFrom, str] | None:
        """Return the top-level import that binds ``name``, with its source name.

        The source name differs from ``name`` for ``from .core import Engine as
        PublicEngine``.
        """
        for node in self.tree.body:
            source = self._bound(node, name)
            if source is not None and isinstance(node, ast.ImportFrom):
                return node, source
        return None

    @staticmethod
    def _bound(node: ast.stmt, name: str) -> str | None:
        """Return the source name ``node`` binds to ``name``, if it is an import."""
        if not isinstance(node, ast.ImportFrom):
            return None
        return next((a.name for a in node.names if (a.asname or a.name) == name), None)


class ModuleIndex:
    """Parse every module under a package root and index it by layout key.

    Files that do not parse are kept aside as skipped paths, never raised: the
    design check is advisory and reports on what it can read.
    """

    _source: ModuleSource
    _modules: dict[str, Module]
    _skipped: list[Path]
    _package_name: str
    _history: CoChanges

    def __new__(
        cls,
        source: ModuleSource,
        *,
        package_name: str | None = None,
        keep: Callable[[Path], bool] | None = None,
        history: CoChanges | None = None,
    ) -> Self:
        """Parse every file ``source`` lists, ``__init__.py`` files first.

        ``package_name`` overrides the scan name; it defaults to the source's.
        ``history`` holds the commits that touched the files, when known.
        A file that does not parse is recorded in ``skipped``, not raised.
        A file ``keep`` turns down is not read at all.
        """
        self = super().__new__(cls)
        self._source = source
        self._history = history or CoChanges()
        self._package_name = package_name or source.package_name
        self._modules = {}
        self._skipped = []
        paths = [p for p in source.files() if keep is None or keep(p)]
        for path in sorted(paths, key=lambda p: (p.name != "__init__.py", p)):
            self._add(path)
        return self

    @property
    def source(self) -> ModuleSource:
        """Return the source files the keys come from."""
        return self._source

    @property
    def history(self) -> CoChanges:
        """Return which commits changed each file; empty when not known."""
        return self._history

    @property
    def package_name(self) -> str:
        """Return the logical scan name, independent of symlink transport."""
        return self._package_name

    @property
    def skipped(self) -> list[Path]:
        """Return files that were read but could not be parsed."""
        return list(self._skipped)

    def modules(self) -> list[Module]:
        """Return every parsed module in path order."""
        return sorted(self._modules.values(), key=lambda m: m.path)

    def key_for(self, path: Path) -> str:
        """Return a parsed file's unique identity, retaining shadowed paths."""
        key = self._source.key_for(path)
        module = self._modules.get(key)
        return (
            key if module is not None and module.path == path else self._path_key(path)
        )

    def get(self, key: str) -> Module | None:
        """Return the module with layout key ``key``, if it was parsed."""
        return self._modules.get(key)

    def component(self, key: str) -> str:
        """Return the top-level sub-package a key belongs to ('' for the root)."""
        if key.startswith("/"):
            parts = key[1:].split("/")
            return parts[0] if len(parts) > 1 else ""
        head = key.split(".")[0]
        return head if self._source.contains(head) else ""

    def interface_methods(self) -> tuple[frozenset[str], ...]:
        """Return the method names of each abstract class in the tree."""
        return tuple(
            frozenset(shape.method_names())
            for module in self._modules.values()
            for shape in module.classes.values()
            if shape.is_abstract
        )

    def _add(self, path: Path) -> None:
        try:
            text = self._source.read_source(path)
            tree = parse_module(text, str(path))
        except (SyntaxError, ValueError):
            self._skipped.append(path)
            return
        classes = {
            node.name: ClassShape(node)
            for node in tree.body
            if isinstance(node, ast.ClassDef)
        }
        import_key = self._source.key_for(path)
        key = self._path_key(path) if import_key in self._modules else import_key
        self._modules[key] = Module(key, path, tree, classes, import_key, text)

    def _path_key(self, path: Path) -> str:
        return "/" + self._source.relative_path(path).as_posix()
