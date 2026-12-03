"""The id of a cause: how a gap is named, and how a part of a name is escaped."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

from .gaps import Gap
from .goalspec import GoalConfigError


class CauseEscape:
    """Encode ``%`` and ``:`` in one part of an id, so an id splits on colons."""

    @staticmethod
    def escape(part: str) -> str:
        """Return ``part`` with ``%`` and ``:`` encoded, so an id splits on colons."""
        return part.replace("%", "%25").replace(":", "%3A")

    @staticmethod
    def unescape(part: str) -> str:
        """Return the text ``escape`` encoded."""
        return part.replace("%3A", ":").replace("%25", "%")


@dataclass(frozen=True, slots=True)
class CauseIds:
    """Builds the id of the cause a gap belongs to, given each module's ring.

    ``rings`` maps a module to the layer that claims it. An edge cause is named
    for the ring that imports, so three ``domain`` modules importing one adapter
    module are one cause.
    """

    rings: Mapping[str, str]

    #: The id prefix of each layers rule whose cause is named for one module.
    LAYER_PREFIXES: ClassVar[dict[str, str]] = {
        "io-edge": "io",
        "unmatched-layer": "layer",
        "unassigned-module": "unassigned",
        "unresolvable-import": "unassigned",
    }
    #: The layers rules whose cause is named for the module's package.
    PACKAGE_RULES: ClassVar[frozenset[str]] = frozenset(
        ("unassigned-module", "unresolvable-import")
    )

    def id_of(self, gap: Gap) -> str:
        """Return the id of the cause ``gap`` belongs to."""
        return f"{gap.check}:{self._body(gap)}"

    def _body(self, gap: Gap) -> str:
        if gap.check == "layers":
            return self._layers_body(gap)
        if gap.check in ("design", "design-advisory"):
            return self._design_body(gap)
        return CauseEscape.escape(gap.module)

    def _layers_body(self, gap: Gap) -> str:
        module = gap.module
        if gap.rule == "layer-edge":
            ring, target = self._ring(module), CauseEscape.escape(gap.symbol)
            return f"edge:{CauseEscape.escape(ring)}:{target}"
        prefix = self.LAYER_PREFIXES.get(gap.rule)
        if prefix is None:
            msg = f"no cause is defined for the layers rule {gap.rule!r}"
            raise GoalConfigError(msg)
        if gap.rule in self.PACKAGE_RULES:
            module = module.rpartition(".")[0] or module
        return f"{prefix}:{CauseEscape.escape(module)}"

    def _ring(self, module: str) -> str:
        if module not in self.rings:
            msg = f"no layer claims {module}, so its import edge has no source ring"
            raise GoalConfigError(msg)
        return self.rings[module]

    @staticmethod
    def _design_body(gap: Gap) -> str:
        rule, key = gap.design_key()
        return f"{rule}:{CauseEscape.escape(key)}"
