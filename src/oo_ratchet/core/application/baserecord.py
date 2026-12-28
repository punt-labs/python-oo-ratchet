"""What the merge base recorded, and which rows and files that binds."""

from __future__ import annotations

from dataclasses import dataclass, field

from oo_ratchet.core.domain.scores import Rows

from .ports import History


@dataclass(frozen=True, slots=True)
class BaseRecord:
    """The baseline committed at the merge base, read with the renames since it.

    ``base`` is that commit, ``None`` when none resolves; a row lacking a metric
    is completed from its tree. ``recorded`` is the whole base baseline, whether
    or not the gate compares with it. ``base_rows`` is the part it does compare
    with, as Check does, so a later commit may give back part of an earlier
    commit's gain while no worse than the base.
    """

    history: History
    renames: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    base: str | None = None
    recorded: Rows | None = None
    base_rows: Rows | None = None

    @classmethod
    def read(
        cls,
        history: History,
        base: str | None,
        renames: dict[str, str],
        *,
        compares_base: bool,
    ) -> BaseRecord:
        """Return the record at ``base``; only ``compares_base`` sets base rows."""
        recorded = None if base is None else history.baseline_at(base)
        base_rows = recorded if compares_base else None
        return cls(history, renames, base, recorded, base_rows)

    def comparison_rows(self, stored: Rows, path: str) -> list[dict[str, float]]:
        """Return the merge-base row, then the in-tree row; a rename uses its source.

        An in-tree row dropped since the base (its file was deleted) leaves the
        base row to compare with.
        """
        old = self.renames.get(path, path)
        held = path in stored or old in stored
        kept = stored if held else self.recorded or {}
        sources = (self.base_rows or {}, kept)
        found = ((rows.get(path) or rows.get(old)) for rows in sources)
        return [row for row in found if row is not None]

    def adds(self, path: str) -> bool:
        """Return whether the branch added ``path``, so no recorded row binds it.

        The base tree has neither it nor its rename source, and neither has a row
        in the baseline committed at the base or at HEAD: a stale base makes a
        file main already scored look added, and that row still binds. With no
        base, or a base baseline that is absent or ``{}``, nothing is added.
        """
        base = self.base
        if base is None or not self.recorded:
            return False
        names = {path, self.renames.get(path, path)}
        if any(self.history.exists_at(base, name) for name in names):
            return False
        head = self.history.baseline_at("HEAD") or {}
        return names.isdisjoint({*self.recorded, *head})
