"""Project a scan into stable design identities and existing OO metrics."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_config import LayerConfigError

from .scan import DesignScanner
from .shadow_keys import DesignKey, KeyChanges

if TYPE_CHECKING:
    from oo_ratchet.core.application.sourceports import RowScorer, SourceTree


class ShadowScan:
    """Reject unreadable Python rather than mistake skipped debt for a trade."""

    _keys: tuple[DesignKey, ...]
    _metrics: dict[str, dict[str, float]]
    _classes: frozenset[tuple[str, str]]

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
        result = scanner.result
        cls._require_readable(result.skipped, scorer.parse_errors, repo)
        package = package_name or source.package_name
        self._keys = tuple(
            DesignKey(
                f.rule,
                cls._module(scanner.module_key(Path(f.path)), package),
                f.symbol,
            )
            for f in result.findings
        )
        self._classes = frozenset(
            (cls._module(key, package), name) for key, name in scanner.classes()
        )
        self._metrics = scorer.rows
        return self

    def changes_to(self, after: ShadowScan) -> KeyChanges:
        """Return how the findings of ``after`` differ from those of this scan."""
        return KeyChanges(self._keys, after._keys, self._classes)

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
