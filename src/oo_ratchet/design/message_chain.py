"""Find the functions that reach through one object into the objects behind it.

``self._order.customer().address().city`` asks an order for its customer, the
customer for its address and the address for its city. The function then
depends on how all three are put together, when it could ask the order.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.astnames import is_property
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.type_reference import type_name

from .receiver_types import known_receivers

if TYPE_CHECKING:
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["message_chain_findings"]

THROUGH = 2
"""The classes a chain reaches through before it is reported."""

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SELF = {"Self", "typing.Self", "typing_extensions.Self"}


def message_chain_findings(
    declarations: list[Declaration], types: ProjectTypes
) -> list[Finding]:
    """Return one finding for each function of ``declarations`` with a chain.

    A chain starts at a parameter or a field of ``self`` whose annotation names
    a class of the tree, and each step is followed through the annotations of
    that class. ``types`` finds the class an annotation names. A step whose
    type is not known ends the chain, so a chain on values from outside the
    tree is never reported. The finding names the function's longest chain.
    """
    classes = {d.key: d for d in declarations if d.kind == "class"}
    found: list[Finding] = []
    for owner in declarations:
        if owner.kind == "class" or not owner.eligible:
            continue
        home = classes.get((owner.module.key, owner.symbol.rpartition(".")[0]))
        chain = _Chains(owner, home, types).longest()
        if chain is not None:
            found.append(owner.finding(Rules.MESSAGE_CHAIN, chain.detail()))
    return found


@dataclass(frozen=True, slots=True)
class _Reach:
    """An expression of a chain: what it is, and the classes it went through."""

    node: ast.AST
    kind: Declaration | None
    """The class of the value, None when the tree does not say."""
    source: tuple[str, str] | None = None
    """The key of the class the value was read from, None for the start."""
    through: tuple[str, ...] = ()

    def reached(self) -> int:
        """Return how many classes the chain reaches through."""
        return len(self.through)

    def detail(self) -> str:
        """Return the chain and the classes it reaches through, for a finding."""
        listed = ", ".join(self.through[:-1]) + " and " + self.through[-1]
        return f"reaches {_text(self.node)} through {listed}"


class _Chains:
    """Follow the chains of one function through the classes of the tree."""

    _owner: Declaration
    _home: Declaration | None
    _types: ProjectTypes
    _starts: dict[str, Declaration]
    _has_self: bool
    _reached: dict[int, _Reach | None]

    def __new__(
        cls, owner: Declaration, home: Declaration | None, types: ProjectTypes
    ) -> Self:
        """Read the typed parameters of the function ``owner``.

        ``home`` is the class a method is in, None for any other function.
        """
        self = super().__new__(cls)
        self._owner = owner
        self._home = home
        self._types = types
        self._reached = {}
        given = {a.arg for a in FunctionShape(owner).parameters()}
        known = known_receivers(owner, types)
        self._starts = {n: c for n, c in known.items() if n in given}
        receiver = owner.receiver
        self._has_self = receiver is not None and receiver.arg == "self"
        return self

    def longest(self) -> _Reach | None:
        """Return the chain through the most classes, None when none is long."""
        steps = (self._reach(n) for n in FunctionShape(self._owner).nodes())
        chains = filter(None, steps)
        best = max(chains, key=_Reach.reached, default=None)
        return best if best is not None and best.reached() >= THROUGH else None

    def _reach(self, node: ast.AST) -> _Reach | None:
        """Return ``node`` as a step of a chain, None when it is not one.

        Each node is followed once, however long the chain that holds it.
        """
        if id(node) not in self._reached:
            self._reached[id(node)] = self._step(node)
        return self._reached[id(node)]

    def _step(self, node: ast.AST) -> _Reach | None:
        step = node.func if isinstance(node, ast.Call) else node
        if not isinstance(step, ast.Attribute):
            return None
        before = self._known(step.value)
        if before is None or before.kind is None:
            return None
        called = step is not node
        kind = _member(self._types, before.kind, step.attr, called=called)
        return _Reach(node, kind, before.kind.key, self._through(before, before.kind))

    def _known(self, node: ast.expr) -> _Reach | None:
        """Return what a step is read from: a start of a chain or another step."""
        if isinstance(node, ast.Name):
            start = self._starts.get(node.id)
        else:
            start = self._field(node)
        return self._reach(node) if start is None else _Reach(node, start)

    def _field(self, node: ast.expr) -> Declaration | None:
        """Return the class of ``self.<field>``, None for any other expression."""
        if self._home is None or not self._has_self:
            return None
        if not isinstance(node, ast.Attribute) or not _is_self(node.value):
            return None
        return _member(self._types, self._home, node.attr, called=False)

    def _through(self, before: _Reach, kind: Declaration) -> tuple[str, ...]:
        """Return the classes a step read from ``before``, a ``kind``, went through.

        The start of the chain is not one: it is the object to ask. Nor is an
        object of the class it was read from, as in a fluent chain, nor one of
        the class the function is in.
        """
        own = self._home.key if self._home is not None else None
        if before.source is None or kind.key in {before.source, own}:
            return before.through
        if kind.symbol in before.through:
            return before.through
        return (*before.through, kind.symbol)


def _is_self(node: ast.expr) -> bool:
    """Return whether node is self, without writing out a long chain."""
    return isinstance(node, ast.Name) and node.id == "self"


def _member(
    types: ProjectTypes, owner: Declaration, name: str, *, called: bool
) -> Declaration | None:
    """Return the class of the member ``name`` of the class ``owner``.

    A method gives its return annotation when ``called``, a property and an
    annotated field theirs when read. None when the annotations do not name a
    class of the tree. The bases of the tree are searched after the class.
    """
    for current in _lineage(types, owner):
        for item in current.node.body:
            if _names(item) == name:
                return _kind(types, current, item, called=called)
    return None


def _lineage(types: ProjectTypes, owner: Declaration) -> list[Declaration]:
    """Return ``owner`` and the classes of the tree it inherits from, nearest first."""
    pending = [owner]
    found: dict[tuple[str, str], Declaration] = {}
    while pending:
        current = pending.pop(0)
        if current.key in found or not isinstance(current.node, ast.ClassDef):
            continue
        found[current.key] = current
        bases = (types.resolve(current.module, b) for b in current.node.bases)
        pending.extend(filter(None, bases))
    return list(found.values())


def _names(item: ast.stmt) -> str:
    """Return the member a statement of a class body declares, "" for none."""
    if isinstance(item, _FUNCTIONS):
        return item.name
    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
        return item.target.id
    return ""


def _kind(
    types: ProjectTypes, owner: Declaration, item: ast.stmt, *, called: bool
) -> Declaration | None:
    """Return the class the member ``item`` of ``owner`` gives, read or called."""
    annotation = _annotation(item, called=called)
    if type_name(annotation) in _SELF:
        return owner
    return types.resolve(owner.module, annotation)


def _annotation(item: ast.stmt, *, called: bool) -> ast.expr | None:
    """Return the annotation that types the member ``item``, read or called."""
    if isinstance(item, ast.AnnAssign):
        return None if called else item.annotation
    if isinstance(item, _FUNCTIONS) and is_property(item) != called:
        return item.returns
    return None


def _text(node: ast.AST) -> str:
    """Return a chain as written, with the arguments of its calls left out."""
    if isinstance(node, ast.Call):
        return _text(node.func) + ("(...)" if node.args or node.keywords else "()")
    if isinstance(node, ast.Attribute):
        return f"{_text(node.value)}.{node.attr}"
    return ast.unparse(node)
