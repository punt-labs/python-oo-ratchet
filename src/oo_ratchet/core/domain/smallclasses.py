"""The classes of one package that do not earn their place, as one problem.

Each finding is small, and a package that holds 200 of them has one large
problem. So their gaps share one cause, named for the package, and their sizes
add up. The gaps of both design checks are in it: ``too-visible`` only advises.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from .findings import Finding, Rules

if TYPE_CHECKING:
    from collections.abc import Iterable

    from .gaps import Gap

NAME = "small-classes"
"""What the cause is called in its id: ``design:small-classes:<package>``."""

CHECK = "design"
"""The check the id names, whichever design check a gap is counted by."""

ROOT = "__init__"
"""The package a module at the top of the scanned tree is in."""

SHOWN = 5

MOVES: dict[str, str] = {
    Rules.NEAR_COPY: "make the copies one class or one table",
    Rules.EMPTY_SUBCLASS: "use its base class and delete it",
    Rules.THIN_WRAPPER: "keep the value in the class that holds it and delete it",
    Rules.HOLLOW_CLASS: "make it a module function",
    Rules.SPLIT_CLASS: "merge it and its siblings into one class, a method each",
    Rules.STATELESS_SINGLE: "make it a module function",
    Rules.PRIVATE_BUNDLE: "move its fields into the class that holds it",
    Rules.LONE_IMPLEMENTATION: "merge it into its one implementation",
    Rules.REFUSED_BEQUEST: "hold an object of its base instead of inheriting from it",
    Rules.MISPLACED_CLASS: "move it beside its user and give it a private name",
    Rules.TOO_VISIBLE: "give it a private name",
}
"""The rules reported per package, each with what to do with one class.

A class that breaks several is reported by the first: a class that should not
exist needs no better place."""


def package_of(module: str) -> str:
    """Return the dotted package of the module key ``module``.

    The key must not be that of a package's ``__init__``, which is the package
    itself: ``Module.package`` tells them apart. A file whose import name
    another file takes has its path as key, for example ``/pkg/mod.py``.
    """
    if module.startswith("/"):
        return module[1:].rpartition("/")[0].replace("/", ".") or ROOT
    return module.rpartition(".")[0] or ROOT


def once_each(findings: Iterable[Finding]) -> list[Finding]:
    """Return ``findings`` with at most one of the rules of ``MOVES`` per class.

    The first of the rules that found the class is kept.
    """
    order = {rule: place for place, rule in enumerate(MOVES)}
    every = list(findings)
    first: dict[tuple[str, str], int] = {}
    for f in every:
        if f.rule in order:
            known = first.get((f.path, f.symbol), order[f.rule])
            first[f.path, f.symbol] = min(known, order[f.rule])
    return [
        f
        for f in every
        if f.rule not in order or order[f.rule] == first[f.path, f.symbol]
    ]


def reason(package: str, gaps: tuple[Gap, ...]) -> str:
    """Return the problem in plain words, with the first ``SHOWN`` of ``gaps``.

    ``gaps`` come worst first.
    """
    top = "at the top of the source tree"
    where = top if package == ROOT else f"in the package {package}"
    found = "1 class" if len(gaps) == 1 else f"{len(gaps)} classes"
    verb = "does not earn its" if len(gaps) == 1 else "do not earn their"
    shown = "; ".join(
        f"`{g.symbol}` in {g.module} ({g.detail}): {MOVES[g.rule]}"
        for g in gaps[:SHOWN]
    )
    more = len(gaps) - SHOWN
    rest = f"; and {more} more" if more > 0 else ""
    counts = Counter(g.rule for g in gaps)
    kinds = ", ".join(f"{n} {rule}" for rule, n in counts.most_common())
    return f"{found} {where} {verb} place ({kinds}). Worst first: {shown}{rest}."
