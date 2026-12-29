"""A tree's suppression counts and the audit record of a write to them."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Self


@dataclass(frozen=True, slots=True)
class Tally:
    """Counts per category and per file; the gate compares their total.

    ``by_file`` keys are repo-relative paths, or a literal per-file-ignores
    pattern from ``pyproject.toml``.
    """

    by_category: Mapping[str, int]
    by_file: Mapping[str, Mapping[str, int]]

    @dataclass(frozen=True, slots=True)
    class Reroot:
        """Replace the path prefix ``old`` with ``new``."""

        old: str
        new: str

    @property
    def total(self) -> int:
        """Return the count across every category."""
        return sum(self.by_category.values())

    def paths(self) -> frozenset[str]:
        """Return the files that carry at least one count."""
        return frozenset(self.by_file)

    def file_total(self, path: str) -> int:
        """Return the count carried by ``path``, 0 when it carries none."""
        return sum(self.by_file.get(path, {}).values())

    def growth(self, base: Tally) -> list[tuple[str, int, int]]:
        """Return (path, base count, count) for each file above its base, sorted."""
        return [
            (path, then, now)
            for path in sorted(self.paths() | base.paths())
            if (now := self.file_total(path)) > (then := base.file_total(path))
        ]

    def accepting(self, pairs: Iterable[tuple[str, str]]) -> Self:
        """Return a copy without the per-file ignores ``pairs`` accept.

        Each ``(pattern, rule)`` pair removes one ``per_file_ignores`` count
        from the file key that is that pattern. A pair with no count to remove
        changes nothing. A key left at zero stays and yields no gap.
        """
        by_file = {path: dict(counts) for path, counts in self.by_file.items()}
        removed = sum(self._decrement(by_file, pattern) for pattern, _ in pairs)
        by_category = dict(self.by_category)
        if removed:
            by_category["per_file_ignores"] -= removed
        return type(self)(by_category, by_file)

    @staticmethod
    def _decrement(by_file: dict[str, dict[str, int]], pattern: str) -> int:
        """Remove one ignore count under ``pattern``; return how many it removed."""
        counts = by_file.get(pattern, {})
        if counts.get("per_file_ignores", 0) <= 0:
            return 0
        counts["per_file_ignores"] -= 1
        return 1

    def rebased(self, root: Tally.Reroot) -> Self:
        """Return a copy with ``by_file`` keys moved onto a new root.

        A tally scanned from a temporary materialization of a git ref and one
        scanned from the work tree name the same files under different roots.
        Only keys rooted under ``root.old`` are rewritten; a per-file-ignores
        key is a literal ``pyproject.toml`` pattern, already repo-relative and
        identical on both sides, and passes through unchanged. A rewritten
        key can land on an untouched per-file-ignores key: counts merge on
        collision, never overwrite. ``by_category`` carries over unchanged.
        """
        by_file: dict[str, dict[str, int]] = {}
        for path, counts in self.by_file.items():
            new_key = (
                root.new + path.removeprefix(root.old)
                if path.startswith(root.old)
                else path
            )
            for category, count in counts.items():
                key = {"per_file_ignores": path}.get(category, new_key)
                merged = by_file.setdefault(key, {})
                merged[category] = merged.get(category, 0) + count
        return type(self)(dict(self.by_category), by_file)


@dataclass(frozen=True, slots=True)
class TallyRecord:
    """One audited write: a baseline update, a relaxed file or a rebaseline.

    ``kind`` is ``update``, ``relaxed`` or ``rebaseline``. ``before`` and
    ``after`` are a file's counts for ``relaxed``; ``before`` is the old total
    (``None`` at first adoption) for ``rebaseline``. ``note`` says why an
    ``update`` wrote without comparing with a base scan, empty when it compared.
    """

    kind: str
    total: int = 0
    by_category: Mapping[str, int] = field(default_factory=dict[str, int])
    file: str | None = None
    before: int | None = None
    after: int | None = None
    reason: str | None = None
    source: str | None = None
    commit: str | None = None
    note: str = ""
