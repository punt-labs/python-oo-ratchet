"""The ports the design and layers scans need from the source they read."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from oo_ratchet.core.domain.modulesource import ModuleSource

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.domain.layer_table import LayerTable


class LayerSettings(Protocol):
    """A layers table and the pyproject it came from."""

    @property
    def table(self) -> LayerTable:
        """Return the table, empty when no pyproject was read."""
        ...

    @property
    def path(self) -> Path | None:
        """Return the pyproject, ``None`` when there is none."""
        ...


class SourceTree(ModuleSource, Protocol):
    """A selected source tree: its files, its anchor and its layer settings."""

    @property
    def anchor(self) -> Path:
        """Return the common physical ancestor of the selection."""
        ...

    @property
    def config_anchor(self) -> Path:
        """Return where ancestor configuration discovery starts."""
        ...

    def layer_settings(
        self, override: Path | None = None, *, parse: bool = True
    ) -> LayerSettings:
        """Read ``override`` or the nearest pyproject above the config anchor.

        With ``parse=False`` only the file is located; its table is empty.
        """
        ...

    def import_limits(self, override: Path | None = None) -> dict[str, float]:
        """Return, by file as the settings name it, the import cap each is granted.

        These are the ``efferent_coupling`` caps of
        ``[tool.oo-ratchet.coupling.caps]`` in the nearest pyproject. With an
        ``override`` layers file no pyproject is read and there are none.

        Raises:
            LayerConfigError: the coupling settings are invalid.
        """
        ...

    def require_package(self, error: type[Exception]) -> None:
        """Raise ``error`` when the selection is not a package."""
        ...


class RowScorer(Protocol):
    """The per-file metric rows of a tree, and the files that did not parse."""

    @property
    def rows(self) -> dict[str, dict[str, float]]:
        """Return each parsed file's gated metric values, keyed by path."""
        ...

    @property
    def parse_errors(self) -> frozenset[str]:
        """Return the paths that failed to parse."""
        ...
