"""The edges a policy change newly condemns, read from the code at the base."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Self

from oo_ratchet.core.application.edgeports import EdgeHistory, Survey, Tightened
from oo_ratchet.core.domain.errors import IncompleteScanError, StateError
from oo_ratchet.core.domain.layer_config import LayerConfig, LayerConfigError
from oo_ratchet.core.domain.layer_edges import Edge
from oo_ratchet.layers.scan import LayerScan, LayersScanError
from oo_ratchet.source_set import Source, SourceSelection
from oo_ratchet.sources import Sources

from . import nullisting
from .edgebasecode import BaseCode
from .scratchtree import GitScratchTree

NO_ROWS = "no rows were accepted as policy tightening"


class BaseTightening(BaseCode):
    """Name the package's modules at a ref, and scan its code under each config."""

    _history: EdgeHistory

    def __new__(cls, root: Path, src: Source, history: EdgeHistory) -> Self:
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

    def violations(
        self, ref: str, configs: Sequence[LayerConfig]
    ) -> tuple[tuple[frozenset[Edge], ...], tuple[str, ...]]:
        """Return the violating edges of the code at ``ref`` under each config.

        The package is read at the directory the work tree selects, in a
        detached checkout of ``ref``. A package that is not there gives no
        edges and a note saying why. Code that cannot be parsed, or a config
        that does not fit it, raises ``StateError``. Both name ``ref`` and leave
        out the scratch path. The notes also name anything the checkout left
        behind.
        """
        scratch = GitScratchTree(self._root)
        with scratch.open(ref) as checkout:
            target = self.target(checkout.root)
            try:
                found = tuple(self._edges(target, c) for c in configs)
                notes: tuple[str, ...] = ()
            except LayersScanError as exc:
                found = ()
                notes = (f"{self._said(ref, exc, checkout.root)}; {NO_ROWS}",)
            except (IncompleteScanError, LayerConfigError) as exc:
                raise StateError(self._said(ref, exc, checkout.root)) from exc
            where = checkout.root
        return found, (*notes, *self._left(where))

    @staticmethod
    def _edges(target: Path | Sources, config: LayerConfig) -> frozenset[Edge]:
        return LayerScan(SourceSelection(target), config).edges

    @staticmethod
    def _said(ref: str, exc: Exception, checkout: Path) -> str:
        reason = str(exc).replace(str(checkout.parent), "<base>")
        return f"base code at {ref[:10]} could not be scanned: {reason}"

    def _left(self, checkout: Path) -> tuple[str, ...]:
        """Return a line for each trace of the scratch checkout still there."""
        args = ["worktree", "list", "--porcelain", "-z"]
        registered = {
            Path(entry.removeprefix("worktree ")).resolve()
            for entry in nullisting.nul_listing(self._root, args)
            if entry.startswith("worktree ")
        }
        stale = "git worktree prune clears it"
        lines = (
            (
                checkout.resolve() in registered,
                f"{checkout} is still registered; {stale}",
            ),
            (checkout.parent.exists(), f"{checkout.parent} could not be removed"),
        )
        return tuple(f"scratch worktree {text}" for found, text in lines if found)
