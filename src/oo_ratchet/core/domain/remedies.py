"""Fixed advice for each kind of gap: no model, no network."""

from __future__ import annotations

import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field

from .causes import Cause, Causes
from .gaps import Gap
from .smallclasses import SHOWN, reason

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

METRIC_ADVICE = {
    "complexity_excess": (
        "Every branch a function holds above 5 counts toward this total, which "
        "is then taken for each 100 code lines of the module. Take "
        "the function with the most branches and move one decision out of it: "
        "turn an if/elif chain on one value into a lookup table, or move a "
        "branch into the class that owns the data it tests. Do not add small "
        "functions or wrap the function in a class: neither lowers the total. "
        "Do not add lines to spread it thinner."
    ),
    "max_complexity": (
        "One function has more than 10 branches. Split it by what each part "
        "decides and name each part for that decision, or turn an if/elif "
        "chain on one value into a lookup table."
    ),
    "module_size": (
        "Delete what nothing uses. Then move one group of code that changes "
        "together into its own module. Do not split one class across files."
    ),
    "max_params": (
        "One function takes more than 5 parameters. Put the parameters that "
        "travel together into one value object and pass that, or move the "
        "function onto the class that already holds them."
    ),
    "encapsulation_ratio": (
        "Rename each public `self.x` set in a method to `self._x`. Callers "
        "that read it get a method on this class that does the work they did "
        "with the value, not a getter."
    ),
    "public_attr_violations": (
        "Rename each public `self.x` set in a method to `self._x`. Callers "
        "that read it get a method on this class that does the work they did "
        "with the value, not a getter."
    ),
    "init_violations": (
        "Replace `__init__` with `__new__` that sets private fields annotated "
        "at class level, or make the class a frozen dataclass when it only "
        "holds values."
    ),
    "future_annotations": (
        "Add `from __future__ import annotations` as the module's first import."
    ),
    "efferent_coupling": (
        "The module imports too many modules of its own package. Pass in "
        "the value it needs in place of importing what makes it, or move the "
        "code that uses a group of those imports to the module that owns them."
    ),
    "public_names": (
        "The module exposes too many public names. Make private what only "
        "this module uses, then move one group of names that are used together "
        "into its own module."
    ),
    "circular_imports": (
        "The module is in an import cycle. Move what both sides need into a "
        "module that imports neither, or pass the value in as an argument."
    ),
    "max_lcom": (
        "A class here has methods that share no field with its other methods: "
        "it is more than one class. Split it by the fields each group of "
        "methods uses. A method that uses no field becomes a module function."
    ),
    "avg_lcom": (
        "A class here has methods that share no field with its other methods: "
        "it is more than one class. Split it by the fields each group of "
        "methods uses. A method that uses no field becomes a module function."
    ),
}
"""What to do about a file metric over its limit, and the move that does not help."""

DESIGN_ADVICE = {
    "near-copy": (
        "Classes that differ only in their data are one class: keep one and "
        "pass the data in, or keep the data in one table."
    ),
    "empty-subclass": (
        "A subclass that adds nothing is its base class under a second name. "
        "Use the base class where the subclass is named, and delete it."
    ),
    "refused-bequest": (
        "A subclass that refuses a method of its base, or uses nothing of it, "
        "is not one of its kind. Hold an object of the base and call it, "
        "instead of inheriting from it."
    ),
    "thin-wrapper": (
        "A class of one field and no behaviour, kept by one class, is that "
        "class's field under a second name. Keep the value itself in the "
        "holder and delete the wrapper. Keep the class when it checks its "
        "value or when signatures name it as a type."
    ),
    "lone-implementation": (
        "An interface with one implementation in its own package, named "
        "nowhere else, is that class under a second name. Name the class "
        "where the interface is named, move what the interface documents "
        "onto it, and delete the interface. Keep the interface when a second "
        "implementation exists outside the scanned source, such as a fake in "
        "the tests."
    ),
    "misplaced-class": (
        "A class with one user belongs in its user's module. A class of a few "
        "fields that one class keeps becomes fields of that class."
    ),
    "too-visible": (
        "A class no other module uses gets a leading underscore. Keep the "
        "public name only when code outside this repository uses it: then "
        "export it from the package's `__init__.py` or list it in `__all__`."
    ),
    "hollow-class": (
        "Make it a module function that takes what the constructor took, and "
        "call that. Keep a class only when a caller keeps the instance and "
        "calls it more than once, or its methods change its fields."
    ),
    "split-class": (
        "Subclasses that are each built for one call are the methods of one "
        "class. Give their base one method for each, and have each caller "
        "build that class and call its method."
    ),
    "private-bundle": (
        "Move the fields into the one class that holds this bundle, or give "
        "this class the methods that work on its fields."
    ),
    "stateless-single-method": (
        "A class with no fields and one method is a function. Make it a "
        "module function and call it."
    ),
    "stateless-function-bag": (
        "A class with no fields is a namespace. Make its methods module "
        "functions, or give the class the value they all take as a parameter."
    ),
    "getter-heavy": (
        "Move the work callers do with the returned values into this class as "
        "methods, then delete the getters nothing else needs."
    ),
    "concrete-cross-package-import": (
        "Declare a Protocol in the importing package for the methods it calls, "
        "and take that type instead of the other package's class."
    ),
    "layer-import": (
        "Pass in what the importer needs, or move the importing code to the "
        "layer that owns it."
    ),
    "domain-io": "Do the IO in an adapter and pass the result in.",
    "unlayered-module": (
        "Add the module to a layer in [tool.oo-ratchet.layers], or move it "
        "under a package a layer claims."
    ),
    "envied-data": (
        "Move the code that reads those fields together onto the data class "
        "as a method."
    ),
    "feature-envy": (
        "Move the function onto the class of the parameter it reads the most."
    ),
    "message-chain": (
        "Ask the first object for what you need: give its class a method that "
        "returns the answer, so this function no longer knows what is behind it."
    ),
    "data-clump": (
        "Pass the class the finding says holds the shared names; with none "
        "named, make one value object of them and pass it in their place."
    ),
    "misplaced-function": (
        "Make the function a method of the project class it works on."
    ),
    "primitive-params": (
        "Replace the bare str and int parameters that mean one thing with a "
        "small value type, or take the object they were read from."
    ),
    "tag-switch": (
        "Replace the branches on the tag with a lookup table from tag to "
        "function, or one class per case."
    ),
    "middle-man": (
        "Have callers use the collaborator directly and delete the forwarding "
        "class, or move real work into it."
    ),
    "temporary-field": (
        "A field one method sets for one or two others is an argument kept "
        "on the object. Pass it as an argument, or move it and those methods "
        "into their own class."
    ),
    "global-state": (
        "A module-level name that functions change is state anyone can "
        "change. Give it to one class that owns it: a field its own methods "
        "change, built once and passed to the code that needs it."
    ),
    "mutable-data": (
        "The caller still holds the value this function changes. Return a new "
        "value instead, move the change into the class that owns it, or name "
        "the function after the change."
    ),
    "shotgun-surgery": (
        "One kind of change edits all these files. Move what changes together "
        "into one module, so that the next change edits one file."
    ),
    "loop-pipeline": (
        "Replace the loop with the expression it spells out: a list, set or "
        "dictionary comprehension, `sum`, `any`, `all` or a generator."
    ),
    "insider-trading": (
        "Move what each takes from the other to the side that uses it, or "
        "give the owner a public method that does the work."
    ),
    "split-cohesion": (
        "The methods form groups that share no field. Split the class along "
        "those groups."
    ),
}
"""What to do about each design finding that has no advice above."""

ADVICE.update(METRIC_ADVICE)
ADVICE.update(DESIGN_ADVICE)

_SHOWN = frozenset(METRIC_ADVICE) | frozenset(DESIGN_ADVICE)
"""The rules whose advice ends with the command that shows the problem."""

_VIEWS = {"design": "list"}
"""The verb that prints a check's findings, when it is not ``show``."""


@dataclass(frozen=True, slots=True)
class Remedies:
    """The reason a cause exists and the one fix the tool suggests for it."""

    table: Mapping[str, str] = field(default_factory=lambda: dict(ADVICE))
    source: str = "<src>"  # shell-ready source arguments, quoted by the caller

    def why(self, cause: Cause) -> str:
        """Return the problem in plain words: one reason for each rule in the cause."""
        if cause.package is not None:
            return reason(cause.package, cause.gaps)
        return " ".join(
            self._reason(cause, rule, gaps) for rule, gaps in self._by_rule(cause)
        )

    def advice(self, cause: Cause) -> str:
        """Return the fixed advice of the cause's rules, in rule order, each once.

        A file metric and a design finding also name the command that shows
        them, so the reader can see the problem and check the fix.
        """
        advice = (
            part
            for rule, gaps in self._by_rule(cause)
            for part in self._parts(rule, gaps[0].check)
        )
        whole = (self._whole(cause),) if cause.package is not None else ()
        return " ".join((*dict.fromkeys(advice), *whole))

    def _whole(self, cause: Cause) -> str:
        """Return how to work a package's small classes, and how to list them all."""
        listing = self.command(f"goal show --cause {shlex.quote(cause.id)}")
        listed = f" Run {listing} to list them all." if cause.clears > SHOWN else ""
        return f"Do the first one, with its copies, in this change.{listed}"

    def _parts(self, rule: str, check: str) -> tuple[str, ...]:
        """Return the advice of one rule, and the command when it is shown by one."""
        fixed = self.table.get(rule)
        if fixed is not None and rule not in _SHOWN:
            return (fixed,)
        return (*((fixed,) if fixed else ()), self._command(check))

    def _command(self, check: str) -> str:
        """Return the sentence naming the command that reports this check."""
        noun = check.removesuffix("-advisory")
        verb = _VIEWS.get(noun, "show")
        return f"Run {self.command(f'{noun} {verb}')} to see it."

    def command(self, verb: str) -> str:
        """Return the backticked command for ``verb`` ("oo show") on this source."""
        return f"`{' '.join(p for p in ('oo-ratchet', verb, self.source) if p)}`"

    def _by_rule(self, cause: Cause) -> list[tuple[str, list[Gap]]]:
        rules: dict[str, list[Gap]] = {}
        for gap in cause.gaps:
            rules.setdefault(gap.rule, []).append(gap)
        return sorted(rules.items())

    def _reason(self, cause: Cause, rule: str, gaps: list[Gap]) -> str:
        if rule in METRIC_ADVICE:
            return " ".join(f"In {g.module}, {g.detail}." for g in gaps)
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
            return f"{len(gaps)} {rule} gap(s) in {names[0]}{_named(gaps)}."
        where = f"{len(names)} modules: {', '.join(names)}"
        return f"{len(gaps)} {rule} gaps in {where}{_named(gaps)}."


def _named(gaps: list[Gap]) -> str:
    """Return up to three of the gaps' symbols, each with what was found."""
    shown = [
        f"`{g.symbol}` ({g.detail})" if g.detail else f"`{g.symbol}`"
        for g in gaps[:3]
        if g.symbol
    ]
    more = len(gaps) - 3
    rest = f" and {more} more" if shown and more > 0 else ""
    return (": " + "; ".join(shown) + rest) if shown else ""
