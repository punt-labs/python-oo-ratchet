"""Find small classes of one package that differ only in their data."""

from __future__ import annotations

import ast
from collections import defaultdict
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.shape import ClassShape
from oo_ratchet.core.domain.smallclasses import package_of

from .class_form import Form, class_form
from .class_weight import ClassWeight

if TYPE_CHECKING:
    from oo_ratchet.core.domain.declaration import Declaration

__all__ = ["near_copy_findings"]

_COPIES = 3
_SMALL = 12
_NAMED = 3


def near_copy_findings(declarations: list[Declaration]) -> list[Finding]:
    """Return a finding for each class that has near-copies in its package.

    Near-copies are at least ``_COPIES`` top-level classes of one package that
    read the same once their own names, their constants and their literal
    collections are left out. Each has methods of at most ``_SMALL``
    statements in all. An interface, an exception, an enum and a value with
    fields of its own are not copies: each gives its data a meaning.
    """
    return [
        owner.finding(Rules.NEAR_COPY, _detail(owner, group))
        for group in _alike(declarations)
        if len(group) >= _COPIES
        for owner in group
    ]


def _alike(declarations: list[Declaration]) -> list[list[Declaration]]:
    """Return the small classes of ``declarations``, by package and form."""
    groups: defaultdict[tuple[str, Form], list[Declaration]] = defaultdict(list)
    for owner in declarations:
        node = owner.node
        if isinstance(node, ast.ClassDef) and _can_be_copy(owner.symbol, node):
            groups[package_of(owner.module.key), class_form(node)].append(owner)
    return list(groups.values())


def _can_be_copy(symbol: str, node: ast.ClassDef) -> bool:
    if "." in symbol or _has_meaning(ClassShape(node)):
        return False
    return 0 < ClassWeight.of(node).work <= _SMALL


def _has_meaning(shape: ClassShape) -> bool:
    """Return whether the class is an interface, or a type of its own data."""
    is_value = shape.is_exempt and (shape.has_state or shape.is_subclass)
    return shape.is_abstract or is_value


def _detail(owner: Declaration, group: list[Declaration]) -> str:
    """Return where the first ``_NAMED`` of the other copies are."""
    others = sorted(f"{o.module.key}.{o.symbol}" for o in group if o is not owner)
    more = len(others) - _NAMED
    rest = f" and {more} more" if more > 0 else ""
    return f"differs only in its data from {', '.join(others[:_NAMED])}{rest}"
