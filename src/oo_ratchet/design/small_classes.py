"""The rules that find a class too small to be one, over one reading of its uses."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .class_uses import ClassUses
from .empty_subclass import empty_subclass_findings
from .lone_implementation import lone_implementation_findings
from .refused_bequest import refused_bequest_findings
from .split_class import split_class_findings
from .sub_scale import sub_scale_findings
from .thin_wrapper import thin_wrapper_findings

if TYPE_CHECKING:
    from collections.abc import Mapping

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.findings import Finding
    from oo_ratchet.core.domain.modules import ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["small_class_findings"]


def small_class_findings(
    declarations: list[Declaration],
    index: ModuleIndex,
    types: ProjectTypes,
    layers: Mapping[str, str | None],
) -> list[Finding]:
    """Return the findings of the rules that judge one class against its uses.

    ``hollow-class`` and ``private-bundle`` (D9 and D10), ``split-class``,
    ``empty-subclass``, ``thin-wrapper``, ``lone-implementation`` and
    ``refused-bequest`` check the classes among ``declarations``. How the
    modules of ``index`` use each class name is
    read once and given to the rules that ask it. ``types`` finds the class
    an import names, and ``layers`` gives the layer of each module key (empty
    without a layer table).
    """
    uses = ClassUses(index.modules())
    return (
        sub_scale_findings(declarations, index, uses)
        + split_class_findings(declarations, uses, types)
        + empty_subclass_findings(declarations, index, types)
        + thin_wrapper_findings(declarations, index, types)
        + lone_implementation_findings(declarations, index, types, layers)
        + refused_bequest_findings(declarations, index, types)
    )
