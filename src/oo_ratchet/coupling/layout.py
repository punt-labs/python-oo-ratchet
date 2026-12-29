"""Find the kind of each file of a source tree, with its layers table."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_config import LayerConfig, LayerConfigError
from oo_ratchet.core.domain.layer_table import LayerTable

from .filekinds import kind_of

if TYPE_CHECKING:
    import ast
    from pathlib import Path

    from oo_ratchet.source_set import SourceSelection

_LOG = logging.getLogger(__name__)
_ENTRY = "entry"


class TreeKinds:
    """Say what kind of file each module of one source selection is."""

    _source: SourceSelection
    _layers: LayerConfig | None

    def __new__(cls, source: SourceSelection) -> Self:
        """Read the four-ring layers table of the project of ``source``.

        A table that cannot be read gives no entry ring, with a warning:
        every module then keeps the ordinary limits, the strict reading. The
        ``layers`` gate is what reports the table itself.
        """
        self = super().__new__(cls)
        self._source = source
        try:
            self._layers = LayerTable.fixed_form(source.layer_settings().table.config())
        except LayerConfigError as exc:
            _LOG.warning("layers table unreadable, no entry ring: %s", exc)
            self._layers = None
        return self

    def of(self, tree: ast.Module, py_file: Path) -> str:
        """Return the kind of ``py_file`` parsed as ``tree``, "" for none."""
        return kind_of(tree, py_file.name, entry=self._in_entry_ring(py_file))

    def _in_entry_ring(self, py_file: Path) -> bool:
        """Return whether the layers table puts ``py_file`` in its entry ring."""
        if self._layers is None:
            return False
        key = self._source.key_for(py_file)
        package = self._source.package_name
        name = package if key == "__init__" else f"{package}.{key}"
        return self._layers.layer(name) == _ENTRY
