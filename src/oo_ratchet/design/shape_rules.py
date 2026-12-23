"""Compose advisory shape rules over the existing declaration/type inventory."""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.domain.findings import Finding
from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.project_types import ProjectTypes

from .class_shape_rules import ClassShapeRules
from .class_uses import ClassUses
from .data_inventory import DataInventory
from .signature_rules import SignatureRules
from .size_rules import SizeRules
from .sub_scale import SubScaleRules


class ShapeRules:
    """Reuse project classes without introducing scope or flow inference."""

    _signatures: SignatureRules
    _classes: ClassShapeRules
    _sizes: SizeRules
    _sub_scale: SubScaleRules

    def __new__(
        cls,
        inventory: DataInventory,
        types: ProjectTypes,
        index: ModuleIndex,
        config: LayerConfig | None,
    ) -> Self:
        """Build the signature, size, class-shape and sub-scale rules."""
        self = super().__new__(cls)
        names = LayerImports(index)
        layers = (
            {m.key: config.layer(names.canonical_name(m)) for m in index.modules()}
            if config is not None
            else {}
        )
        self._signatures = SignatureRules(inventory, layers)
        self._classes = ClassShapeRules(inventory, types)
        uses = ClassUses(m.tree for m in index.modules())
        self._sub_scale = SubScaleRules(inventory, index.interface_methods(), uses)
        self._sizes = SizeRules(index, inventory)
        return self

    def findings(self) -> list[Finding]:
        """Collect D5-D10 and all Tier 0 cap findings."""
        return (
            self._signatures.findings()
            + self._classes.findings()
            + self._sub_scale.findings()
            + self._sizes.findings()
        )
