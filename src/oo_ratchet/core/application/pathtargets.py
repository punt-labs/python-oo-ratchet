"""Targets that differ by file: a file-name rule and exact-path caps."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from oo_ratchet.core.domain.metrics import Metric


@dataclass(frozen=True, slots=True)
class PathTargets:
    """Which metrics a file is judged by, when a rule or a cap names it.

    ``names`` replace a metric's target for every file of that exact name (a
    gate's entry-point module, for example). ``exact`` replace it for one
    repository-relative path (a configured cap). An exact entry wins.
    """

    files: tuple[tuple[str, tuple[Metric, ...]], ...] = ()
    exact: Mapping[str, tuple[Metric, ...]] = field(
        default_factory=lambda: dict[str, tuple[Metric, ...]]()
    )

    def metrics_for(self, path: str, base: tuple[Metric, ...]) -> tuple[Metric, ...]:
        """Return ``base`` with the replacements that apply to ``path``."""
        replaced = {m.name: m for m in base}
        for name, metrics in self.files:
            if PurePosixPath(path).name == name:
                replaced.update((m.name, m) for m in metrics)
        replaced.update((m.name, m) for m in self.exact.get(path, ()))
        return tuple(replaced[m.name] for m in base)

    def names(self, path: str) -> bool:
        """Return whether any rule or cap applies to ``path``."""
        name = PurePosixPath(path).name
        return path in self.exact or any(name == n for n, _ in self.files)
