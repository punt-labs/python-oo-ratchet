"""What changed between two sets of baseline rows."""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.domain.scores import Rows

from .policy import GatePolicy

Deltas = dict[str, dict[str, list[float]]]


class RowChanges:
    """The metrics that differ between the recorded rows and the current ones.

    A metric the old row lacks counts from ``0.0``; one the new row lacks (the
    scorer does not emit it) counts to ``0.0``. Only the policy's metrics
    judge a file with an old row: it is ``lost`` when one is worse, ``gained``
    when none is worse and one is strictly better. A metric the policy does not
    track stays in ``deltas`` but makes a file neither.
    """

    _deltas: Deltas
    _lost: frozenset[str]
    _gained: frozenset[str]

    def __new__(cls, policy: GatePolicy, old: Rows, new: Rows) -> Self:
        """Diff the ``old`` rows against the ``new`` ones under ``policy``."""
        self = super().__new__(cls)
        self._deltas = {
            path: diff
            for path, entry in new.items()
            if (diff := cls._diff(old.get(path, {}), entry))
        }
        judged = cls._judged(policy, self._deltas, old)
        self._lost = frozenset(
            p for p, d in judged.items() if policy.for_path(p).loosens(d)
        )
        self._gained = (
            frozenset(p for p, d in judged.items() if policy.improved_count({p: d}))
            - self._lost
        )
        return self

    @staticmethod
    def _judged(policy: GatePolicy, deltas: Deltas, old: Rows) -> Deltas:
        """Return the changes of files with an old row, in the policy's metrics."""
        gated = set(policy.names)
        return {
            path: {m: d for m, d in deltas[path].items() if m in gated}
            for path in deltas.keys() & old.keys()
        }

    @property
    def deltas(self) -> Deltas:
        """Return ``{path: {metric: [old, new]}}`` for every changed file."""
        return self._deltas

    @property
    def gained(self) -> int:
        """Return how many files with an old row changed for the better."""
        return len(self._gained)

    @property
    def lost(self) -> int:
        """Return how many files with an old row changed for the worse."""
        return len(self._lost)

    @staticmethod
    def _diff(old: dict[str, float], entry: dict[str, float]) -> dict[str, list[float]]:
        names = [*entry, *(m for m in old if m not in entry)]  # scorer order first
        pairs = {m: [old.get(m, 0.0), entry.get(m, 0.0)] for m in names}
        # A new metric is always a change (it counts from 0.0); a retired one
        # changes only if its old value was not the 0.0 it is reported as.
        return {
            m: pair for m, pair in pairs.items() if m not in old or pair[0] != pair[1]
        }
