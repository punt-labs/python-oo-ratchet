"""Fixed advice for each kind of gap: no model, no network."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from .causes import Cause

ADVICE = {
    "layer-edge": (
        "Move what the importers use behind a Protocol in the application ring and "
        "implement it in an adapter."
    ),
    "io-edge": (
        "Move the IO behind a port in the application layer, implemented in an adapter."
    ),
    "unassigned-module": (
        "Add the module to a layer in [tool.oo-ratchet.layers], or move it under "
        "a package a layer claims."
    ),
    "unresolvable-import": "Make the relative import stay inside the package.",
    "unmatched-layer": (
        "Fix the layer's prefixes so it claims a module, or remove the layer."
    ),
    "size-cap": "Split it by what it does.",
    "thick-entry": "Move the branching into a class.",
}


@dataclass(frozen=True, slots=True)
class Remedies:
    """The reason a cause exists and the one fix the tool suggests for it."""

    table: Mapping[str, str] = field(default_factory=lambda: dict(ADVICE))

    def why(self, cause: Cause) -> str:
        """Return one sentence naming the problem in plain words."""
        first = cause.gaps[0]
        count = cause.modules
        modules = "module" if count == 1 else "modules"
        verb = "imports" if count == 1 else "import"
        if first.rule == "layer-edge":
            ring = cause.id.split(":")[2]
            who = (
                f"{first.module} ({ring})"
                if count == 1
                else f"{count} {ring} {modules}"
            )
            return f"{who} {verb} {first.symbol}, which {ring} may not."
        if first.rule == "io-edge":
            return f"{first.module} imports {first.symbol}, which does IO."
        if first.rule == "unmatched-layer":
            return f"The layer {first.module!r} claims no module."
        if first.rule == "unassigned-module":
            return f"{count} {modules} belong to no layer."
        if first.rule == "unresolvable-import":
            return f"{first.module} imports past the package root."
        return f"{cause.clears} {first.rule} gap(s) in {first.module}."

    def advice(self, cause: Cause) -> str:
        """Return the fixed advice for the rule of the cause's first gap."""
        first = cause.gaps[0]
        return self.table.get(
            first.rule, f"Run the {first.check} check and fix what it reports."
        )
