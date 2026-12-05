"""Scan a package's code as it stood at the base, in a detached checkout."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from oo_ratchet.core.domain.errors import IncompleteScanError, StateError
from oo_ratchet.core.domain.layer_config import LayerConfig, LayerConfigError
from oo_ratchet.core.domain.layer_edges import Edge
from oo_ratchet.layers.scan import LayerScan, LayersScanError
from oo_ratchet.source_set import SourceSelection
from oo_ratchet.sources import Sources

from . import nullisting
from .edgebaseroot import BaseRoot
from .scratchtree import GitScratchTree

NO_ROWS = "no rows were accepted as policy tightening"


class BaseScanner(BaseRoot):
    """Scan the package's code at a ref under each config asked for."""

    def violations(
        self, ref: str, configs: Sequence[LayerConfig]
    ) -> tuple[tuple[frozenset[Edge], ...], tuple[str, ...]]:
        """Return the violating edges of the code at ``ref`` under each config.

        The package is read at the directory the work tree selects, in a
        detached checkout of ``ref``. A package that is not there gives no
        edges and a note saying why. Code that cannot be parsed, or a config
        that does not fit it, raises ``StateError``. Both name ``ref`` and leave
        out the scratch path. The notes also name anything the checkout left
        behind. Configs that are all alike condemn nothing new: no checkout is made
        and nothing is returned.
        """
        if all(c.same_as(configs[0]) for c in configs):
            return (), ()
        scratch = GitScratchTree(self._root)
        with scratch.open(ref) as checkout:
            target = self.located(checkout.root, ref)
            found, notes = self._read(ref, configs, target, checkout.root)
            where = checkout.root
        return found, (*notes, *self._left(where))

    @classmethod
    def _read(
        cls,
        ref: str,
        configs: Sequence[LayerConfig],
        target: Path | Sources,
        checkout: Path,
    ) -> tuple[tuple[frozenset[Edge], ...], tuple[str, ...]]:
        """Scan the package at ``target`` of ``ref``, or say why it cannot be."""
        try:
            return tuple(cls._edges(target, c) for c in configs), ()
        except LayersScanError as exc:
            return (), (f"{cls._said(ref, exc, checkout)}; {NO_ROWS}",)
        except (IncompleteScanError, LayerConfigError) as exc:
            raise StateError(cls._said(ref, exc, checkout)) from exc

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
