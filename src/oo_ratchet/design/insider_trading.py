"""Two classes, or two modules, that use each other's private names: Insider Trading."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules

from .data_fields import DataFields
from .insider_imports import import_trading_findings
from .insider_receivers import PrivateReads
from .trading_pairs import is_test_module, mutual_pairs

if TYPE_CHECKING:
    from oo_ratchet.core.domain.modules import ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["insider_trading_findings"]

type _Key = tuple[str, str]
type _Uses = dict[tuple[_Key, _Key], set[str]]
"""For each class and another: the private fields the first uses of the second."""

_UNKNOWN: _Key = ("", "")
"""Stands among a class's ancestors for a base that cannot be resolved."""


def insider_trading_findings(
    index: ModuleIndex, declarations: list[Declaration], types: ProjectTypes
) -> list[Finding]:
    """Return one finding for each pair that trades private names both ways.

    Two classes among ``declarations`` trade when each reads or writes a
    private field of the other, through a receiver whose class is written
    down (``PrivateReads``). A class and its own subclass may share. The modules
    of ``index`` are paired by what they import. The modules of the tests are
    left out.
    """
    classes = _classes(declarations)
    uses = _uses(classes, declarations, types)
    place = {key: (d.module.path, d.node.lineno) for key, d in classes.items()}
    traded = [
        _finding(classes[a], classes[b], uses[a, b], uses[b, a])
        for a, b in mutual_pairs(uses, place)
        if not _related(classes[a], classes[b], types)
    ]
    return traded + import_trading_findings(index)


def _classes(declarations: list[Declaration]) -> dict[_Key, Declaration]:
    """Return the classes among ``declarations`` that are not the tests'."""
    return {
        d.key: d
        for d in declarations
        if d.kind == "class" and not is_test_module(d.module.key)
    }


def _finding(
    first: Declaration, second: Declaration, taken: set[str], given: set[str]
) -> Finding:
    """Return the finding on ``first``, which trades with the class ``second``."""
    return first.finding(
        Rules.INSIDER_TRADING,
        f"uses {_fields(second, taken)}, and {second.symbol} "
        f"uses {_fields(first, given)}",
    )


def _fields(owner: Declaration, names: set[str]) -> str:
    """Return the fields ``names`` of the class ``owner``, in words."""
    return ", ".join(f"{owner.symbol}.{name}" for name in sorted(names))


def _uses(
    classes: dict[_Key, Declaration],
    declarations: list[Declaration],
    types: ProjectTypes,
) -> _Uses:
    """Return which private fields of each other the ``classes`` use.

    A method among ``declarations`` uses them for the class that holds it.
    """
    uses: _Uses = {}
    reads = PrivateReads(types)
    for method in declarations:
        holder = (method.module.key, method.symbol.rpartition(".")[0])
        owner = classes.get(holder)
        if owner is None or method.kind != "method":
            continue
        for target, name in reads.of(method, owner):
            other = target.key != owner.key and target.key in classes
            if other and name in DataFields(target).names():
                uses.setdefault((owner.key, target.key), set()).add(name)
    return uses


def _related(first: Declaration, second: Declaration, types: ProjectTypes) -> bool:
    """Return whether one of the two classes may be a subclass of the other.

    It may when either has a base that cannot be resolved.
    """
    above_first = _ancestors(first, types)
    above_second = _ancestors(second, types)
    either = above_first | above_second
    return _UNKNOWN in either or second.key in above_first or first.key in above_second


def _ancestors(owner: Declaration, types: ProjectTypes) -> set[_Key]:
    """Return every project class ``owner`` inherits from, and ``_UNKNOWN``."""
    seen: set[_Key] = set()
    pending = [owner]
    while pending:
        low = pending.pop()
        for base in getattr(low.node, "bases", []):
            named = base.value if isinstance(base, ast.Subscript) else base
            high = types.resolve(low.module, named)
            if high is None:
                seen.add(_UNKNOWN)
            elif high.key not in seen:
                seen.add(high.key)
                pending.append(high)
    return seen
