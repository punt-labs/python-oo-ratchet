"""Compose advisory data and shape checks over one declaration/type inventory."""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.domain.findings import Finding
from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.project_types import ProjectTypes

from .clump_rules import ClumpRules
from .data_inventory import DataInventory
from .envy_rules import EnvyRules
from .misplaced_rule import MisplacedRule
from .move_imports import MoveImports
from .placement import Placement
from .shape_rules import ShapeRules


class DataRules:
    """Keep data placement checks independent of layer-rule configuration presence."""

    _inventory: DataInventory
    _types: ProjectTypes
    _shapes: ShapeRules
    _index: ModuleIndex
    _layers: LayerConfig | None

    def __new__(
        cls,
        index: ModuleIndex,
        config: LayerConfig | None,
        layers: LayerConfig | None = None,
    ) -> Self:
        """Build the declaration inventory, project types and shape rules.

        ``config`` is the layer table in its fixed four-layer form, which
        decides the modules the data and shape rules cover. ``layers`` is the
        table in either form, which decides where a function may not move.
        """
        self = super().__new__(cls)
        self._inventory = DataInventory(index, config)
        self._types = ProjectTypes(index, self._inventory.declarations())
        self._shapes = ShapeRules(self._inventory, self._types, index, config)
        self._index = index
        self._layers = layers
        return self

    def findings(self, limits: dict[str, float] | None = None) -> list[Finding]:
        """Return deterministic data-placement, shape and size findings.

        ``limits`` holds, by file as the settings name it, the import cap the coupling
        settings grant; a file without one has the coupling gate's default.
        """
        moves = MoveImports(self._index, limits or {})
        places = Placement(self._types, moves, self._layers)
        return (
            EnvyRules(self._inventory, self._types).findings()
            + ClumpRules(self._inventory).findings()
            + MisplacedRule(self._inventory, self._types, places).findings()
            + self._shapes.findings()
        )
