"""Compose advisory shape rules over the existing declaration/type inventory."""

from __future__ import annotations

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.project_types import ProjectTypes

from .class_shape_rules import class_shape_findings
from .empty_subclass import empty_subclass_findings
from .signature_rules import signature_findings
from .size_rules import size_findings
from .sub_scale import sub_scale_findings
from .thin_wrapper import thin_wrapper_findings


def shape_findings(
    declarations: list[Declaration],
    types: ProjectTypes,
    index: ModuleIndex,
    config: LayerConfig | None,
) -> list[Finding]:
    """Collect D5-D10, near-copies, empty subclasses, thin wrappers and Tier 0 caps.

    The signature, class-shape, sub-scale, empty-subclass, thin-wrapper and size
    rules check
    ``declarations`` and reuse the project classes of ``types`` without
    introducing scope or flow inference.
    """
    names = LayerImports(index)
    layers = (
        {m.key: config.layer(names.canonical_name(m)) for m in index.modules()}
        if config is not None
        else {}
    )
    sub_scale = sub_scale_findings(declarations, index)
    return (
        signature_findings(declarations, layers, _constructors(declarations, sub_scale))
        + class_shape_findings(declarations, types)
        + sub_scale
        + empty_subclass_findings(declarations, index, types)
        + thin_wrapper_findings(declarations, index, types)
        + size_findings(index.modules(), declarations)
    )


def _constructors(
    declarations: list[Declaration], sub_scale: list[Finding]
) -> frozenset[tuple[str, str]]:
    """Return the key of each constructor of a public class ``sub_scale`` calls hollow.

    A hollow class is a function, so its constructor's parameters are that
    function's and the primitive check reads them. A private class would be
    a private function, which that check does not read.
    """
    hollow = {(f.path, f.symbol) for f in sub_scale if f.rule == Rules.HOLLOW_CLASS}
    return frozenset(
        (owner.module.key, f"{owner.symbol}.{name}")
        for owner in declarations
        if (owner.finding(Rules.HOLLOW_CLASS, "").path, owner.symbol) in hollow
        and "._" not in f".{owner.symbol}"
        for name in ("__init__", "__new__")
    )
