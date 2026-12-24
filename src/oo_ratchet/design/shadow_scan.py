"""Project a scan into stable design identities and existing OO metrics."""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.layer_config import LayerConfigError

from .scan import DesignScanner
from .shadow_keys import DesignKey, KeyChanges

if TYPE_CHECKING:
    from oo_ratchet.core.application.sourceports import RowScorer, SourceTree


class ShadowScan:
    """Reject unreadable Python rather than mistake skipped debt for a trade."""

    _keys: tuple[DesignKey, ...]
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
        self._keys = tuple(
            DesignKey(
                f.rule,
                cls._module(scanner.module_key(Path(f.path)), package),
                f.symbol,
            )
            for f in scanner.findings
        )
        self._classes = {
            (cls._module(key, package), name): node
            for (key, name), node in scanner.classes().items()
        }
        self._metrics = scorer.rows
        return self

    def changes_to(self, after: ShadowScan) -> KeyChanges:
        """Return how the findings of ``after`` differ from those of this scan."""
        existing = self._classes.keys() | self._renamed(after)
        return KeyChanges(self._keys, after._keys, frozenset(existing))

    def _renamed(self, after: ShadowScan) -> set[tuple[str, str]]:
        """Return the misplaced classes of ``after`` whose module got a new name.

        Such a class was misplaced here, its code is the same, and it is gone
        from its old module. One that went away accounts for one that is new.
        """
        gone = Counter(
            (name, ast.dump(self._classes[module, name]))
            for module, name in self._misplaced() - after._classes.keys()
        )
        found: set[tuple[str, str]] = set()
        for key in sorted(after._misplaced() - self._classes.keys()):
            same = (key[1], ast.dump(after._classes[key]))
            if gone[same]:
                gone[same] -= 1
                found.add(key)
        return found

    def _misplaced(self) -> set[tuple[str, str]]:
        """Return the module and name of each misplaced class."""
        rule = Rules.MISPLACED_CLASS
        return {(k.module, k.symbol) for k in self._keys if k.rule == rule}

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
