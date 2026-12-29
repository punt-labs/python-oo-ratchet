"""What a ring suggestion reads from each module: IO, entry signals, ring markers."""

from __future__ import annotations

import ast
import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.io_libraries import DOMAIN_IO, IoLibraries
from oo_ratchet.core.domain.layer_config import LayerConfig, LayerConfigError
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.modules import Module, ModuleIndex
from oo_ratchet.core.domain.parsed import as_strings, is_table
from oo_ratchet.core.domain.targets import ImportTargets

from .io_sites import io_names
from .package_edges import PackageEdges
from .ring_intent import IO_KEY
from .suggest_values import ModuleFacts

ENTRY_LIBRARIES = ("argparse", "typer")
_NAME = r"[^\W\d]\w*"
_DOTTED = rf"{_NAME}(?:\.{_NAME})*"
_EXTRA = r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?"
_EXTRAS = rf"\[\s*(?:{_EXTRA}(?:\s*,\s*{_EXTRA})*)?\s*\]"
# module[.module]*, then optionally ":" object[.object]*, then optionally
# [extra, ...] of PEP 508 extra names; the list may be empty, as PEP 508 allows.
# Anchored by fullmatch: importlib.metadata's own pattern accepts any text
# inside the brackets.
ENTRY_POINT = re.compile(
    rf"(?P<module>{_DOTTED})(?:\s*:\s*{_DOTTED})?(?:\s*{_EXTRAS})?"
)
ROOT_EVIDENCE = "package root (placed in entry by vox, lux and z-spec)"
WHERE = "[tool.oo-ratchet.suggest]"
# Suggest counts these on top of the gate's list: a wrong "no IO" here puts
# hardware or network code in ``domain``, while adding them to the gate's list
# would fail repositories that pass today.
SUGGEST_IO = DOMAIN_IO.extended(
    (
        "ssl",
        "signal",
        "select",
        "selectors",
        "socketserver",
        "multiprocessing",
        "mmap",
        "fcntl",
        "termios",
        "dbm",
        "shelve",
        "zipfile",
        "tarfile",
        "fileinput",
        "webbrowser",
        "http.client",
        "http.server",
        "xmlrpc",
        "ftplib",
        "smtplib",
        "poplib",
        "imaplib",
        "uvicorn",
        "websockets",
        "aiohttp",
        "aiofiles",
        "urllib3",
        "boto3",
        "botocore",
        "redis",
        "psycopg",
        "psycopg2",
        "psycopg_pool",
        "websocket",
        "serial_asyncio",
        "psutil",
        "serial",
        "sounddevice",
        "soundfile",
        "pyaudio",
        "pydub",
        "mutagen",
    )
)


def _document(pyproject: Path | None) -> dict[str, object]:
    """Return the parsed ``pyproject``; an empty document when there is none."""
    if pyproject is None:
        return {}
    try:
        return tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise LayerConfigError(f"cannot read {pyproject}: {exc}") from exc


class ConsoleScripts:
    """The modules the nearest pyproject's ``[project.scripts]`` names."""

    _targets: dict[str, list[str]]
    _found: bool

    def __new__(cls, pyproject: Path | None) -> Self:
        """Read the scripts table of ``pyproject``; none is read when it is ``None``.

        Raises:
            LayerConfigError: When the file cannot be read or a script is not an
                entry point.
        """
        self = super().__new__(cls)
        self._found = pyproject is not None
        self._targets = cls._read(pyproject)
        return self

    @property
    def found(self) -> bool:
        """Return whether a pyproject was there to read."""
        return self._found

    def scripts(self, module: str) -> list[str]:
        """Return the sorted names of the scripts whose target is ``module``."""
        return sorted(self._targets.get(module, []))

    @staticmethod
    def _module(target: object) -> str | None:
        """Return the module of a ``module[:object] [extras]`` value, or ``None``."""
        match = (
            ENTRY_POINT.fullmatch(target.strip()) if isinstance(target, str) else None
        )
        return match.group("module") if match else None

    @classmethod
    def _read(cls, pyproject: Path | None) -> dict[str, list[str]]:
        project = _document(pyproject).get("project", {})
        scripts = project.get("scripts", {}) if is_table(project) else None
        if not is_table(scripts):
            raise LayerConfigError(f"{pyproject}: [project.scripts] must be a table")
        found: dict[str, list[str]] = {}
        for name, target in scripts.items():
            module = cls._module(target)
            if module is None:
                msg = f"{pyproject}: [project.scripts] {name!r}: {target!r} is not"
                raise LayerConfigError(f"{msg} an entry point (module[:object])")
            found.setdefault(module, []).append(name)
        return found


class PackageFacts:
    """Collect ``ModuleFacts`` for every module of a package, the root included.

    Imports come from the gate's own edge extractor (``StrictViolations``), so
    re-export hops and literal dynamic imports count here exactly as they do
    when the gate checks the table.
    """

    _index: ModuleIndex
    _edges: PackageEdges
    _names: LayerImports
    _scripts: ConsoleScripts
    _libraries: IoLibraries

    def __new__(
        cls, index: ModuleIndex, scripts: ConsoleScripts, libraries: IoLibraries
    ) -> Self:
        """Bind the index, console scripts and IO libraries; build the extractor."""
        self = super().__new__(cls)
        self._index = index
        self._edges = PackageEdges(index, LayerConfig({}))
        self._names = LayerImports(index)
        self._scripts = scripts
        self._libraries = libraries
        return self

    def all(self) -> list[ModuleFacts]:
        """Return the facts of each module, the package root included, by name.

        The gate names a module by its canonical name, so files that share one
        (``pkg/a.py`` and ``pkg/a/__init__.py``) are one unclassifiable entry
        under that name, listing every file; none of them is placed.
        """
        package = self._index.package_name
        bad = {site.rsplit(":", 1)[0] for _, site, _ in self._edges.unresolvable()}
        groups: dict[str, list[Module]] = {}
        for module in self._index.modules():
            name = self._names.canonical_name(module)
            groups.setdefault(name, []).append(module)
        rows = [
            self._of(name, mods[0], bad)
            if len(mods) == 1
            else self._shadowed(name, mods)
            for name, mods in groups.items()
        ]
        rows = [self._as_root(f) if f.name == package else f for f in rows]
        return sorted(rows, key=lambda f: f.name)

    @staticmethod
    def _as_root(facts: ModuleFacts) -> ModuleFacts:
        """Mark the package root; adopters place it in ``entry``."""
        return replace(facts, entry=(ROOT_EVIDENCE, *facts.entry), root=True)

    def _shadowed(self, name: str, mods: list[Module]) -> ModuleFacts:
        files = ", ".join(
            sorted(self._index.source.relative_path(m.path).as_posix() for m in mods)
        )
        why = f"shadowed: {len(mods)} files are module {name}: {files}"
        return ModuleFacts(name, (), (), (), why)

    def _of(self, name: str, module: Module, bad: set[str]) -> ModuleFacts:
        io = io_names(module, self._index.package_name, self._libraries)
        imports = {t for _, _, t in self._edges.targets(module)} - {name}
        unresolvable = (
            "unresolvable relative import climbs above the package root"
            if str(module.path) in bad
            else None
        )
        marker, problem = self._marker(module)
        return ModuleFacts(
            name,
            tuple(sorted(io)),
            self._entry(name, module),
            tuple(sorted(imports)),
            unresolvable,
            marker=marker,
            marker_problem=problem,
        )

    def _entry(self, name: str, module: Module) -> tuple[str, ...]:
        roots = self._roots(module.tree)
        return (
            *(f"imports {lib}" for lib in ENTRY_LIBRARIES if lib in roots),
            *(f"console script {s}" for s in self._scripts.scripts(name)),
        )

    @staticmethod
    def _roots(tree: ast.Module) -> set[str]:
        """Return the top-level packages ``tree`` imports when it runs."""
        skip = ImportTargets.type_only(tree)
        return {
            name.partition(".")[0]
            for node in ast.walk(tree)
            if id(node) not in skip
            for name in PackageFacts._absolute(node)
        }

    @staticmethod
    def _absolute(node: ast.AST) -> list[str]:
        """Return the modules an absolute import statement names."""
        if isinstance(node, ast.Import):
            return [alias.name for alias in node.names]
        if isinstance(node, ast.ImportFrom) and not node.level and node.module:
            return [node.module]
        return []

    @staticmethod
    def _marker(module: Module) -> tuple[str | None, str | None]:
        """Return the top-level ``__ring__`` string as ``(marker, problem)``.

        The last assignment wins. A value that is not a string literal is a
        problem, not a ring; the module is never imported.
        """
        found: tuple[str | None, str | None] = (None, None)
        for node in module.tree.body:
            value = PackageFacts._assigned(node)
            if value is None:
                continue
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                found = (value.value, None)
            else:
                found = (None, "__ring__ must be a string literal")
        return found

    @staticmethod
    def _assigned(node: ast.stmt) -> ast.expr | None:
        """Return the value a top-level ``__ring__ = ...`` statement assigns."""
        value: ast.expr | None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        else:
            return None
        named = any(isinstance(t, ast.Name) and t.id == "__ring__" for t in targets)
        return value if named else None


@dataclass(frozen=True, slots=True)
class SuggestSettings:
    """The ``[tool.oo-ratchet.suggest]`` table: ring names and IO libraries.

    ``ring_names`` is the rest of the table as written; ``RingIntent`` checks
    it. ``io`` is the built-in libraries plus the ones the ``io`` key adds.
    """

    ring_names: dict[str, object]
    io: IoLibraries

    @classmethod
    def read(cls, pyproject: Path | None) -> SuggestSettings:
        """Read the table of ``pyproject``; none is read when it is ``None``.

        Raises:
            LayerConfigError: When the file cannot be read, the table is not a
                table, ``io`` is not a list or an entry is not a dotted name.
        """
        table = cls._table(pyproject)
        added = as_strings(table.get(IO_KEY, []))
        if added is None or not all(added):
            raise LayerConfigError(f"{WHERE} {IO_KEY} must be a list of module names")
        for name in added:
            # A name no import can spell would be listed as counted and match nothing.
            if not all(part.isidentifier() for part in name.split(".")):
                msg = f"{WHERE} {IO_KEY}: {name!r} is not a module name"
                raise LayerConfigError(msg)
        rest = {key: value for key, value in table.items() if key != IO_KEY}
        return cls(rest, SUGGEST_IO.extended(tuple(added)))

    @staticmethod
    def _table(pyproject: Path | None) -> dict[str, object]:
        node: object = _document(pyproject)
        for key in ("tool", "oo-ratchet", "suggest"):
            if not is_table(node) or key not in node:
                return {}
            node = node[key]
        if not is_table(node):
            raise LayerConfigError(f"{pyproject}: {WHERE} is not a table")
        return node
