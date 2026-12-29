"""Project a scan into stable design identities and existing OO metrics."""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.layer_config import LayerConfigError

from .scan import DesignScanner
from .shadow_keys import DesignKey, KeyChanges, Moves

if TYPE_CHECKING:
    from collections.abc import Iterable

    from oo_ratchet.core.application.sourceports import RowScorer, SourceTree


class ShadowScan:
    """Reject unreadable Python rather than mistake skipped debt for a trade."""

    _found: tuple[tuple[DesignKey, str], ...]
    _files: dict[str, str]
    _metrics: dict[str, dict[str, float]]
    _classes: dict[tuple[str, str], ast.AST]

    def __new__(
        cls,
        source: SourceTree,
        repo: Path,
        layers: Path | None,
        scorer: RowScorer,
        *,
        package_name: str | None = None,
    ) -> Self:
        """Scan ``source`` and keep its finding keys and metrics.

        Raises:
            ValueError: a file under ``source`` is unreadable or unparseable.
            LayerConfigError: the layer table is invalid.
        """
        self = super().__new__(cls)
        scanner = cls._scanner(source, repo, layers, package_name)
        cls._require_readable(scanner.result.skipped, scorer.parse_errors, repo)
        package = package_name or source.package_name
        modules = {
            path: cls._module(key, package)
            for path, key in scanner.module_keys().items()
        }
        self._files = cls._by_repo_path(modules, repo)
        self._found = tuple(
            (DesignKey(f.rule, modules[Path(f.path)], f.symbol), f.target)
            for f in scanner.findings
        )
        self._classes = {
            (cls._module(key, package), name): node
            for (key, name), node in scanner.classes().items()
        }
        self._metrics = scorer.rows
        return self

    def changes_to(
        self, after: ShadowScan, renames: dict[str, str], *, moved: bool = False
    ) -> KeyChanges:
        """Return how the findings of ``after`` differ from those of this scan.

        ``renames`` maps the new path of each renamed file to its old path,
        both relative to the repository root. A finding of a renamed module is
        compared under the new module name. A class of a renamed module counts
        as one of the base only where it was misplaced there.

        ``moved`` says this scan is of another directory than that of
        ``after``. A name both use then says nothing, so only the findings and
        classes of renamed files are compared.
        """
        moves = self._moves(after, renames, only_renamed=moved)
        keys = tuple(
            (key.renamed(moves, target), key)
            for key, target in self._found
            if moves.carries(key.module)
        )
        classes = {
            (moves.name(m), n): node
            for (m, n), node in self._classes.items()
            if moves.carries(m)
        }
        renamed = moves.new_names()
        unmoved = {key for key in classes if key[0] not in renamed}
        misplaced = self._misplaced(key for key, _ in keys)
        existing = unmoved | self._reshuffled(after, classes, misplaced)
        current = tuple(key for key, _ in after._found)
        return KeyChanges(keys, current, frozenset(existing))

    def _moves(
        self, after: ShadowScan, renames: dict[str, str], *, only_renamed: bool
    ) -> Moves:
        """Return the renames of the files both this scan and ``after`` read."""
        names = {
            self._files[old]: after._files[new]
            for new, old in renames.items()
            if old in self._files and new in after._files
        }
        return Moves(names, only_renamed)

    def _reshuffled(
        self,
        after: ShadowScan,
        classes: dict[tuple[str, str], ast.AST],
        misplaced: set[tuple[str, str]],
    ) -> set[tuple[str, str]]:
        """Return the misplaced classes of ``after`` that moved to a new module.

        ``classes`` and ``misplaced`` are those of this scan, under the names
        the renames gave. Such a class was misplaced here, its code is the
        same, and it is gone from its module. One that went away accounts for
        one that is new.
        """
        gone = Counter(
            (name, ast.dump(classes[module, name]))
            for module, name in misplaced - after._classes.keys()
        )
        found: set[tuple[str, str]] = set()
        now = self._misplaced(key for key, _ in after._found)
        for key in sorted(now - classes.keys()):
            same = (key[1], ast.dump(after._classes[key]))
            if gone[same]:
                gone[same] -= 1
                found.add(key)
        return found

    @staticmethod
    def _misplaced(keys: Iterable[DesignKey]) -> set[tuple[str, str]]:
        """Return the module and name of each misplaced class among ``keys``."""
        rule = Rules.MISPLACED_CLASS
        return {(k.module, k.symbol) for k in keys if k.rule == rule}

    @staticmethod
    def _by_repo_path(modules: dict[Path, str], repo: Path) -> dict[str, str]:
        """Return the module names by the path git gives each file of ``repo``."""
        root = repo.resolve()
        resolved = ((path.resolve(), name) for path, name in modules.items())
        return {
            path.relative_to(root).as_posix(): name
            for path, name in resolved
            if path.is_relative_to(root)
        }

    @property
    def metrics(self) -> dict[str, dict[str, float]]:
        """Return the OO scorer's per-file projection."""
        return self._metrics

    @staticmethod
    def _scanner(
        source: SourceTree, repo: Path, layers: Path | None, package_name: str | None
    ) -> DesignScanner:
        try:
            return DesignScanner(source, layers, package_name=package_name)
        except LayerConfigError as exc:
            raise LayerConfigError(str(exc).replace(str(repo), "<repo>")) from exc

    @staticmethod
    def _require_readable(
        skipped: tuple[Path, ...], unparsed: frozenset[str], repo: Path
    ) -> None:
        broken = sorted({p.relative_to(repo).as_posix() for p in skipped} | unparsed)
        if broken:
            raise ValueError(f"unreadable or unparseable Python: {', '.join(broken)}")

    @staticmethod
    def _module(key: str, package_name: str) -> str:
        if key.startswith("/"):
            return package_name + ":" + key[1:]
        return package_name + ("" if key == "__init__" else "." + key)
