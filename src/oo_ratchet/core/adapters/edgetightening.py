"""The edges a policy change newly condemns, read from the code at the base."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Self

from oo_ratchet.core.application.edgeports import EdgeHistory, Survey, Tightened
from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_edges import Edge
from oo_ratchet.source_set import Source

from .edgebasescan import NO_ROWS, BaseScanner


class BaseTightening(BaseScanner):
    """Say which new baseline rows a reviewed policy tightening condemns."""

    _history: EdgeHistory

    def __new__(cls, root: Path, src: Source, history: EdgeHistory) -> Self:
        """Bind the repository ``root``, the package ``src`` and the ``history``."""
        self = super().__new__(cls, root, src)
        self._history = history
        return self

    def tightened(
        self, scan: Survey, base: str | None, wanted: frozenset[Edge]
    ) -> Tightened:
        """Return which of the ``wanted`` new rows a reviewed policy change condemns.

        A row counts when the code at ``base`` holds it, the base policy allowed
        it and the current policy condemns it. An import added by the change is
        not in the base code, so it never counts. Nothing is read from git when
        no row is wanted or the policy did not change. When the base cannot
        answer, no row counts and the notes say why.
        """
        none = frozenset[Edge]()
        if not wanted:
            return none, ()
        if base is None:
            return none, (f"no base commit to compare; {NO_ROWS}",)
        then = self._history.policy_at(base, scan.config_path, strict=False)
        if then is None:
            return none, (f"no layer config at base {base[:10]}; {NO_ROWS}",)
        notes: list[str] = []

        def scan_base(configs: Sequence[LayerConfig]) -> tuple[frozenset[Edge], ...]:
            found, said = self.violations(base, configs)
            notes.extend(said)
            return found

        return scan.tightened_over(then, scan_base), tuple(notes)
