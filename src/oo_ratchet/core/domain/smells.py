"""The code smell each design rule reports, and when to leave a finding alone.

A smell does not always mark a problem. The names are those of Beck and
Fowler's catalogue where the rule reports one of its smells.
"""

from __future__ import annotations

_NO_CHOICE = "never: this is a rule of the layer table, not a judgement call."

SMELLS: dict[str, tuple[str, str]] = {
    "stateless-single-method": (
        "Lazy Element",
        "the class is passed to other code as an object that satisfies an interface.",
    ),
    "stateless-function-bag": (
        "Lazy Element",
        (
            "the class is passed to other code as an object that satisfies an "
            "interface, or its methods are replaced in a subclass."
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
        "Inappropriate Intimacy",
        "the two packages always change and are released together.",
    ),
    "layer-import": ("Dependency Rule violation", _NO_CHOICE),
    "domain-io": ("Dependency Rule violation", _NO_CHOICE),
    "unlayered-module": ("Dependency Rule violation", _NO_CHOICE),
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
        "the function belongs to a layer the class must not import.",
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
        "the field is a cache of a value that is costly to compute.",
    ),
    "global-state": (
        "Global Data",
        "the name is a registry filled once at import time and only read after.",
    ),
    "hollow-class": (
        "Lazy Element",
        (
            "the class is named as a type in signatures, or a second "
            "implementation of it exists."
        ),
    ),
    "split-class": (
        "Lazy Element",
        (
            "the subclasses are chosen at run time and callers hold them through "
            "the base class."
        ),
    ),
    "private-bundle": (
        "Lazy Element",
        (
            "the fields are passed around together inside the module more often "
            "than they are read apart."
        ),
    ),
    "near-copy": (
        "Duplicated Code",
        "the classes are expected to grow apart and only look alike today.",
    ),
    "empty-subclass": (
        "Lazy Element",
        "the name is caught as an exception type or tested with isinstance.",
    ),
    "thin-wrapper": (
        "Lazy Element",
        "the class checks its value, or signatures name it as a type.",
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
        "the base class is an interface whose method is optional by design.",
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
    "size-cap": (
        "Large Class or Long Function",
        "never: the symbol is over a hard ceiling. Split it by what each part does.",
    ),
}
"""For each design rule: the smell it reports, and when a finding should stay."""
