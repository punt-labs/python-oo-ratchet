"""Compose advisory data and shape checks over one declaration/type inventory."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.core.domain.project_types import ProjectTypes

from .clump_rules import clump_findings
from .data_inventory import DataInventory
from .envy_rules import envy_findings
from .insider_trading import insider_trading_findings
from .message_chain import message_chain_findings
from .mutable_data import mutable_data_findings
from .place_rules import place_findings
from .placement import Placement
from .shape_rules import shape_findings

if TYPE_CHECKING:
    from oo_ratchet.core.domain.findings import Finding
    from oo_ratchet.core.domain.layer_config import LayerConfig
    from oo_ratchet.core.domain.modules import ModuleIndex


def data_findings(
    index: ModuleIndex,
    config: LayerConfig | None,
    layers: LayerConfig | None,
    limits: dict[str, float],
) -> list[Finding]:
    """Return deterministic data-placement, shape and size findings.

    The data placement checks do not depend on a layer table being present.
    ``config`` is the layer table in its fixed four-layer form, which
    decides the modules the data and shape rules cover. ``layers`` is the
    table in either form, which decides where a function may not move.
    ``limits`` holds, by the absolute path of a file, the import cap the coupling
    settings grant; a file without one has the coupling gate's default.
    """
    declarations = DataInventory(index, config).declarations()
    types = ProjectTypes(index, declarations)
    places = Placement(types, index, layers, limits)
    return (
        envy_findings(declarations, types)
        + message_chain_findings(declarations, types)
        + clump_findings(declarations)
        + mutable_data_findings(declarations, types)
        + insider_trading_findings(index, declarations, types)
        + place_findings(index, declarations, types, places)
        + shape_findings(declarations, types, index, config)
    )
