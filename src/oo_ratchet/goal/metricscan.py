"""Build the oo and coupling gauges, refusing a scan that is not complete."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.gitrepo import GitRepo

from .metricgauge import CouplingGauge, OoGauge
from .metricgauge import UnscannableSourceError as UnscannableSourceError

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalcheck import Gauge
    from oo_ratchet.core.domain.goalspec import Target
    from oo_ratchet.source_set import SourceSelection


class RepoRoot:
    """The root the gates use: the git top level of the working directory."""

    @staticmethod
    def of_cwd() -> Path:
        """Return the git top level of the cwd, else the cwd.

        Any git failure reads as "not in a repository", exactly as in the gates
        (``GitRepo``), so the goal and the gates score the same tree.
        """
        return GitRepo.stateless(Path.cwd()).root or Path.cwd()


class MetricGauges:
    """The gauges of the declared ``oo`` and ``coupling`` targets.

    Nothing is looked up, and no git process starts, unless one is declared.
    """

    _oo: Target | None
    _coupling: Target | None
    _selection: SourceSelection

    def __new__(
        cls, oo: Target | None, coupling: Target | None, selection: SourceSelection
    ) -> Self:
        self = super().__new__(cls)
        self._oo = oo
        self._coupling = coupling
        self._selection = selection
        return self

    def gauges(self) -> tuple[tuple[Target, Gauge], ...]:
        """Return each declared metric target with its gauge.

        Raises ``UnscannableSourceError`` when the selection holds no Python
        file or a directory of it cannot be listed.
        """
        declared = [(self._oo, OoGauge), (self._coupling, CouplingGauge)]
        wanted = [(t, g) for t, g in declared if t is not None]
        if not wanted:
            return ()
        self._require_complete()
        root = RepoRoot.of_cwd()
        return tuple((t, gauge(self._selection, root)) for t, gauge in wanted)

    def _require_complete(self) -> None:
        if not self._selection.files():
            msg = f"no Python files under {self._selection}"
            raise UnscannableSourceError(msg)
        unlistable: list[str] = []
        for root in self._selection.roots:
            for _ in os.walk(
                root, onerror=lambda e: unlistable.append(str(e.filename))
            ):
                pass
        if unlistable:
            msg = (
                f"cannot read {', '.join(sorted(unlistable))}: "
                "the scan would be incomplete"
            )
            raise UnscannableSourceError(msg)
