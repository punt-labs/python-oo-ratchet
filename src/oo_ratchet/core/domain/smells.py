"""The code smell each design rule reports, and when to leave a finding alone.

A smell does not always mark a problem. The names are those of Beck and
Fowler's catalogue where the rule reports one of its smells.
"""

from __future__ import annotations

_NO_CHOICE = "never: this is a rule of the layer table, not a judgement call."

SMELLS: dict[str, tuple[str, str]] = {
    "stateless-single-method": (
        "Lazy Element",
        ("the interface the class satisfies is defined outside the scanned source."),
    ),
    "stateless-function-bag": (
        "Lazy Element",
        (
            "the interface the class satisfies is defined outside the scanned "
            "source, or code outside it receives the class as a value."
        ),
    ),
    "getter-heavy": (
        "Data Class",
        (
            "the class is a record that crosses a boundary: a message, a row, a "
            "parsed file."
        ),
    ),
    "concrete-cross-package-import": (
        "Dependency Inversion violation",
        ("the two packages always change and are released together."),
    ),
    "layer-import": ("Dependency Rule violation", _NO_CHOICE),
    "domain-io": ("Dependency Rule violation", _NO_CHOICE),
    "unlayered-module": ("Module missing from the layer table", _NO_CHOICE),
    "thick-entry": (
        "Long Function",
        "the branches only choose which command to run and decide nothing else.",
    ),
    "envied-data": (
        "Data Class",
        "the class is a message: one side builds it so that another can read it.",
    ),
    "feature-envy": (
        "Feature Envy",
        (
            "the function turns the object into another form (a report, a wire "
            "format) that the object should not know about."
        ),
    ),
    "message-chain": (
        "Message Chains",
        (
            "the chain walks plain data, such as a parsed document, not objects "
            "with behaviour."
        ),
    ),
    "data-clump": (
        "Data Clumps",
        (
            "the owners are on two sides of a boundary and convert in one place: "
            "sharing a type would tie the two sides together."
        ),
    ),
    "misplaced-function": (
        "Feature Envy",
        (
            "the function does work the class should not know about, such as IO "
            "or building a report."
        ),
    ),
    "primitive-params": (
        "Primitive Obsession",
        (
            "no value carries a rule that is checked in more than one place: a "
            "wrapper would be a class with no behaviour."
        ),
    ),
    "tag-switch": (
        "Repeated Switches",
        "this is the only place that branches on the tag.",
    ),
    "middle-man": (
        "Middle Man",
        (
            "the class exists to keep its callers from depending on the "
            "collaborator: a port or an adapter."
        ),
    ),
    "split-cohesion": (
        "Large Class",
        (
            "the groups of methods are one idea to its callers and are always "
            "used together."
        ),
    ),
    "temporary-field": (
        "Temporary Field",
        (
            "the field is set in one phase and read in a later one, and one "
            "caller runs both."
        ),
    ),
    "global-state": (
        "Global Data",
        "the name is a registry filled once at import time and only read after.",
    ),
    "mutable-data": (
        "Mutable Data",
        (
            "the change is what the function is for: it fills or updates the "
            "value, and its caller knows."
        ),
    ),
    "shotgun-surgery": (
        "Shotgun Surgery",
        "the files are the two sides of a port and its adapter.",
    ),
    "hollow-class": (
        "Lazy Element",
        ("code outside this repository names the class as a type."),
    ),
    "split-class": (
        "Lazy Element",
        ("code outside this repository holds the subclasses through the base class."),
    ),
    "private-bundle": (
        "Lazy Element",
        ("the fields are always replaced together, as one value."),
    ),
    "near-copy": (
        "Duplicated Code",
        "the classes are expected to grow apart and only look alike today.",
    ),
    "empty-subclass": (
        "Lazy Element",
        ("code outside this repository uses the name."),
    ),
    "thin-wrapper": (
        "Lazy Element",
        ("code outside this repository uses the class as a type."),
    ),
    "lone-implementation": (
        "Speculative Generality",
        (
            "a second implementation exists outside the scanned source, such as "
            "a fake in the tests."
        ),
    ),
    "refused-bequest": (
        "Refused Bequest",
        (
            "the method is an optional step this class turns off on purpose, "
            "and callers still use the class as its base."
        ),
    ),
    "misplaced-class": (
        "Lazy Element",
        (
            "the two files change in different commits, or a second user is "
            "about to appear."
        ),
    ),
    "too-visible": (
        "Indecent Exposure",
        "code outside this repository imports the name.",
    ),
    "loop-pipeline": (
        "Loops",
        "the loop reads more clearly than the comprehension, as with a long condition.",
    ),
    "insider-trading": (
        "Insider Trading",
        "the two are one idea split across two files and always change together.",
    ),
    "size-cap": (
        "Large Class, Long Function or Long Parameter List",
        (
            "never: the symbol is over a hard ceiling. Split it by what each "
            "part does, or group its parameters into the type they belong to."
        ),
    ),
}
"""For each design rule: the smell it reports, and when a finding should stay."""
