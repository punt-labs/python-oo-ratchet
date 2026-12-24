"""Compose advisory shape rules over the existing declaration/type inventory."""

from __future__ import annotations

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding
from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.project_types import ProjectTypes

from .class_shape_rules import class_shape_findings
from .signature_rules import signature_findings
from .size_rules import size_findings
from .sub_scale import sub_scale_findings


def shape_findings(
    declarations: list[Declaration],
    types: ProjectTypes,
    index: ModuleIndex,
    config: LayerConfig | None,
) -> list[Finding]:
    """Collect D5-D10 and all Tier 0 cap findings.

    The signature, class-shape, sub-scale and size rules check
    ``declarations`` and reuse the project classes of ``types`` without
    introducing scope or flow inference.
    """
    names = LayerImports(index)
    layers = (
        {m.key: config.layer(names.canonical_name(m)) for m in index.modules()}
        if config is not None
        else {}
    )
    return (
        signature_findings(declarations, layers)
        + class_shape_findings(declarations, types)
        + sub_scale_findings(declarations, index)
        + size_findings(index.modules(), declarations)
    )
