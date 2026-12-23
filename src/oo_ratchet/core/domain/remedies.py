"""Fixed advice for each kind of gap: no model, no network."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from .causes import Cause, Causes
from .gaps import Gap

ADVICE = {
    "layer-edge": (
        "Pass in what the importer needs, or move the importing code to the ring "
        "that owns it. Only when it must call out, put a Protocol in the "
        "application ring and implement it in an adapter."
    ),
    "io-edge": (
        "Do the IO in an adapter and pass the result in. Only when the code must "
        "do IO midway, put a port in the application layer and implement it in "
        "an adapter."
    ),
    "unassigned-module": (
        "Add the module to a layer in [tool.oo-ratchet.layers], or move it under "
        "a package a layer claims."
    ),
    "unresolvable-import": "Make the relative import stay inside the package.",
    "unmatched-layer": (
        "Fix the layer's prefixes so it claims a module, or remove the layer."
    ),
    "size-cap": "Delete what nothing uses, then split what is left by what it does.",
    "thick-entry": (
        "Move the branching into the code that owns the data it tests: an "
        "existing class or a module function."
    ),
}


_VIEWS = {"design": "list"}
"""The verb that prints a check's findings, when it is not ``show``."""


@dataclass(frozen=True, slots=True)
class Remedies:
    """The reason a cause exists and the one fix the tool suggests for it."""

    table: Mapping[str, str] = field(default_factory=lambda: dict(ADVICE))
    source: str = "<src>"  # shell-ready source arguments, quoted by the caller

    def why(self, cause: Cause) -> str:
        """Return the problem in plain words: one reason for each rule in the cause."""
        return " ".join(
            self._reason(cause, rule, gaps) for rule, gaps in self._by_rule(cause)
        )

    def advice(self, cause: Cause) -> str:
        """Return the fixed advice of the cause's rules, in rule order, each once."""
        advice = (
            self.table.get(rule, self._generic(gaps[0].check))
            for rule, gaps in self._by_rule(cause)
        )
        return " ".join(dict.fromkeys(advice))

    def _generic(self, check: str) -> str:
        """Return the fallback advice: a command that runs and reports this check."""
        noun = check.removesuffix("-advisory")
        verb = _VIEWS.get(noun, "show")
        return f"Run `oo-ratchet {noun} {verb} {self.source}` and fix what it reports."

    def _by_rule(self, cause: Cause) -> list[tuple[str, list[Gap]]]:
        rules: dict[str, list[Gap]] = {}
        for gap in cause.gaps:
            rules.setdefault(gap.rule, []).append(gap)
        return sorted(rules.items())

    def _reason(self, cause: Cause, rule: str, gaps: list[Gap]) -> str:
        name = "_reason_" + rule.replace("-", "_")
        make = getattr(self, name, self._reason_other)
        return str(make(cause, gaps))

    @staticmethod
    def _reason_layer_edge(cause: Cause, gaps: list[Gap]) -> str:
        count = len({g.module for g in gaps})
        ring = Causes.unescape(cause.id.split(":")[2])
        target = gaps[0].symbol
        if count == 1:
            return f"{gaps[0].module} ({ring}) imports {target}, which {ring} may not."
        return f"{count} {ring} modules import {target}, which {ring} may not."

    @staticmethod
    def _reason_io_edge(_: Cause, gaps: list[Gap]) -> str:
        symbols = sorted({g.symbol for g in gaps})
        calls = [
            f"{x.removeprefix('builtins.')} ({x})" for x in symbols if "builtins." in x
        ]
        imports = [x for x in symbols if "builtins." not in x]
        what: list[str] = []
        if imports:
            what.append("imports " + ", ".join(imports))
        if calls:
            what.append("imports or calls " + ", ".join(calls))
        return f"{gaps[0].module} {' and '.join(what)}, which do IO."

    @staticmethod
    def _reason_unmatched_layer(_: Cause, gaps: list[Gap]) -> str:
        return f"The layer {gaps[0].module!r} claims no module."

    @staticmethod
    def _reason_unassigned_module(_: Cause, gaps: list[Gap]) -> str:
        count = len({g.module for g in gaps})
        return (
            "1 module belongs to no layer."
            if count == 1
            else f"{count} modules belong to no layer."
        )

    @staticmethod
    def _reason_unresolvable_import(_: Cause, gaps: list[Gap]) -> str:
        count = len({g.module for g in gaps})
        who = "1 module imports" if count == 1 else f"{count} modules import"
        return f"{who} past the package root."

    @staticmethod
    def _reason_other(_: Cause, gaps: list[Gap]) -> str:
        names = sorted({g.module for g in gaps})
        rule = gaps[0].rule
        if len(names) == 1:
            return f"{len(gaps)} {rule} gap(s) in {names[0]}."
        return f"{len(gaps)} {rule} gaps in {len(names)} modules: {', '.join(names)}."
