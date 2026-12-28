"""Two classes, or two modules, that use each other's private names: Insider Trading."""

from __future__ import annotations

import ast
import re
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules

from .data_fields import DataFields
from .field_types import declared_type, direct_types
from .insider_imports import import_trading_findings
from .receiver_types import known_receivers
from .syntax_nodes import of_kind
from .trading_pairs import is_test_module, mutual_pairs

if TYPE_CHECKING:
    from oo_ratchet.core.domain.modules import ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["insider_trading_findings"]

_PRIVATE = re.compile(r"_(?!_)")
"""The start of a private name: one underscore, not two."""

type _Key = tuple[str, str]
type _Uses = dict[tuple[_Key, _Key], set[str]]
"""For each class and another: the private fields the first uses of the second."""


def insider_trading_findings(
    index: ModuleIndex, declarations: list[Declaration], types: ProjectTypes
) -> list[Finding]:
    """Return one finding for each pair that trades private names both ways.

    Two classes among ``declarations`` trade when each reads or writes a
    private field of the other, through a receiver whose class is written
    down: an annotation, a constructor call, a field of a declared type or
    the class name itself. A class and its own subclass may share. The modules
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
    for method in declarations:
        holder = (method.module.key, method.symbol.rpartition(".")[0])
        owner = classes.get(holder)
        if owner is None or method.kind != "method":
            continue
        for target, name in _used(method, owner, types):
            if target.key != owner.key and target.key in classes:
                uses.setdefault((owner.key, target.key), set()).add(name)
    return uses


def _used(
    method: Declaration, owner: Declaration, types: ProjectTypes
) -> list[tuple[Declaration, str]]:
    """Return each private field of a class that ``method`` of ``owner`` uses."""
    known = known_receivers(method, types)
    reached = [
        (_receiver_class(node.value, owner, known, types), node.attr)
        for node in of_kind(ast.walk(method.node), ast.Attribute)
        if _PRIVATE.match(node.attr)
    ]
    return [(c, n) for c, n in reached if c and n in DataFields(c).names()]


def _receiver_class(
    value: ast.expr,
    owner: Declaration,
    known: dict[str, Declaration],
    types: ProjectTypes,
) -> Declaration | None:
    """Return the class ``value`` is, or is an instance of, when the code says so."""
    match value:
        case ast.Name(id=name):
            return known.get(name, types.resolve(owner.module, value))
        case ast.Attribute(value=ast.Name(id="self" | "cls"), attr=field):
            return _field_class(owner, field, types)
        case _:
            return None


def _field_class(
    owner: Declaration, field: str, types: ProjectTypes
) -> Declaration | None:
    """Return the project class ``owner`` declares for its field ``field``."""
    noted = declared_type(owner.node, field)
    named = [] if noted is None else direct_types(noted)
    classes = [types.resolve(owner.module, t) for t in named]
    return next(filter(None, classes), None)


def _related(first: Declaration, second: Declaration, types: ProjectTypes) -> bool:
    """Return whether one of the two classes is a subclass of the other."""
    pairs = ((first, second), (second, first))
    return any(high.key in _ancestors(low, types) for low, high in pairs)


def _ancestors(owner: Declaration, types: ProjectTypes) -> set[_Key]:
    """Return every project class ``owner`` inherits from."""
    seen: set[_Key] = set()
    pending = [owner]
    while pending:
        low = pending.pop()
        for base in getattr(low.node, "bases", []):
            named = base.value if isinstance(base, ast.Subscript) else base
            high = types.resolve(low.module, named)
            if high is not None and high.key not in seen:
                seen.add(high.key)
                pending.append(high)
    return seen
