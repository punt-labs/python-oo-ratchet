"""Read a source tree from disk and score it for coupling."""

from __future__ import annotations

import ast
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.coupling.packagemodules import PackageModules
from oo_ratchet.source_set import Source, SourceSelection

from .config import CouplingConfig
from .graph import ImportGraph
from .layout import TreeKinds
from .metrics import module_coupling_metrics
from .packageinit import PackageInit
from .packages import PackageMetrics, score_packages
from .scorer import CouplingScorer

if TYPE_CHECKING:
    from oo_ratchet.source_set import Source


class _CouplingTree:
    """Own discovery of the files a coupling scan covers."""

    _source: SourceSelection
    _file: Path | None

    def __new__(cls, target: Source) -> Self:
        """Select the source files of ``target`` and its namespace."""
        self = super().__new__(cls)
        source = SourceSelection(target)
        self._file = source.file
        self._source = SourceSelection(self._file.parent if self._file else source)
        return self

    @property
    def source(self) -> SourceSelection:
        """Return the namespace-wide source selection."""
        return self._source

    @property
    def is_file(self) -> bool:
        """Return whether the target is one legacy file, not a package tree."""
        return self._file is not None

    @cached_property
    def modules(self) -> frozenset[str]:
        """Return every namespace-relative module key."""
        return frozenset(map(self._source.key_for, self._source.files()))

    @cached_property
    def package(self) -> PackageModules:
        """Return the scanned modules as the package imports are resolved in."""
        source = self._source
        return PackageModules(self.modules, source.package_name, flat=source.flat)

    def resolver(self, py_file: Path) -> ImportResolver:
        """Return what resolves the imports written in ``py_file``."""
        return ImportResolver(
            self._source.key_for(py_file),
            self.package,
            is_package=py_file.name == "__init__.py",
        )

    @property
    def files(self) -> list[Path]:
        """Return selected files, not siblings of a legacy file target."""
        return [self._file] if self._file else self._source.files()


class _TreeScan:
    """Read a ``_CouplingTree`` and score it with its import graph.

    Keys are normalized repo-relative (POSIX) against ``root`` so scorer
    output, baseline keys, and diff paths all intersect cleanly regardless
    of how the target path was spelled on the command line.
    """

    _tree: _CouplingTree
    _root: Path
    _config: CouplingConfig
    _graph: ImportGraph
    _kinds: TreeKinds

    def __new__(cls, tree: _CouplingTree, root: Path, config: CouplingConfig) -> Self:
        """Read the import edges of ``tree`` unless it is a single file."""
        self = super().__new__(cls)
        self._tree = tree
        self._kinds = TreeKinds(tree.source)
        self._root = root
        self._config = config
        self._graph = ImportGraph({} if tree.is_file else self._read_edges())
        return self

    @property
    def graph(self) -> ImportGraph:
        """Return the import graph across every selected portion."""
        return self._graph

    def scorer(self) -> CouplingScorer:
        """Return the scorer over every file and sub-package of the tree."""
        cycle = frozenset(self._graph.cycle_members())
        scored = [self._safe_score(f, cycle) for f in self._tree.files]
        rows = [row for row, _ in scored]
        kinds = {str(row["file"]): kind for row, kind in scored if kind}
        return CouplingScorer(rows, self._packages(), self._config.caps, kinds)

    def _packages(self) -> tuple[PackageMetrics, ...]:
        """Return package metrics only for whole-tree scans."""
        if self._tree.is_file:
            return ()
        source = self._tree.source
        inits = tuple(self._package_init(d) for d in source.package_dirs())
        return tuple(score_packages(inits, self._graph))

    def _read_edges(self) -> dict[str, set[str]]:
        """Parse every module of the selection into its internal import edges."""
        source = self._tree.source
        edges: dict[str, set[str]] = {}
        for py_file in sorted(source.files()):
            key = source.key_for(py_file)
            try:
                tree = ast.parse(source.read_source(py_file), filename=str(py_file))
            except SyntaxError:
                # An unparseable module is omitted from the import graph; the
                # scorer records it as an error row, which fails the run.
                continue
            edges[key] = self._tree.resolver(py_file).internal_imports(tree)
        return edges

    def _package_init(self, pkg_dir: Path) -> PackageInit:
        init = pkg_dir / "__init__.py"
        name = self._tree.source.key_for(init)
        if not init.exists():
            return PackageInit(name, None)
        return PackageInit(name, self._tree.source.read_source(init))

    def _safe_score(
        self, py_file: Path, cycle: frozenset[str]
    ) -> tuple[dict[str, float | int | str], str]:
        """Return the row of ``py_file`` and its kind, "" for an ordinary file."""
        key = self._normalize(py_file)
        source = self._tree.source
        try:
            tree = ast.parse(source.read_source(py_file), filename=str(py_file))
        except SyntaxError as exc:
            return {"file": key, "error": str(exc)}, ""
        mod_key = source.key_for(py_file)
        metrics = module_coupling_metrics(
            tree, self._tree.resolver(py_file), self._config.stateless_values
        )
        metrics["circular_imports"] = 1 if mod_key in cycle else 0
        return {"file": key, **metrics}, self._kinds.of(tree, py_file)

    def _normalize(self, path: Path) -> str:
        resolved = path.resolve()
        try:
            return resolved.relative_to(self._root.resolve()).as_posix()
        except ValueError:
            return path.as_posix()


def score_path(
    target: Source, repo_root: Path | None = None, config: CouplingConfig | None = None
) -> CouplingScorer:
    """Read ``target`` from disk and return its coupling scorer."""
    root = repo_root if repo_root is not None else Path.cwd()
    settings = config if config is not None else CouplingConfig()
    return _TreeScan(_CouplingTree(target), root, settings).scorer()
