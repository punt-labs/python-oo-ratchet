"""What the local names of one method stand for."""

from __future__ import annotations

import ast
from collections import Counter, defaultdict

from oo_ratchet.core.domain.astnames import Method
from oo_ratchet.core.domain.instance_exprs import Receivers

_BINDERS: dict[type[ast.AST], str] = {
    ast.arg: "arg",
    ast.FunctionDef: "name",
    ast.AsyncFunctionDef: "name",
    ast.ClassDef: "name",
    ast.ExceptHandler: "name",
    ast.MatchAs: "name",
    ast.MatchStar: "name",
    ast.MatchMapping: "rest",
}
"""The attribute that names what a node of each kind binds."""


def bindings(method: Method) -> Counter[str]:
    """Return how often each name is bound anywhere in ``method``.

    A parameter, an assignment or ``del``, a ``def``, ``class``, import,
    ``except``, ``match`` capture, ``global`` or ``nonlocal`` binds a name, in
    nested scopes too; the method's own name is no local of it. A name counted
    once holds what that one binding gave it.
    """
    inside = (n for child in ast.iter_child_nodes(method) for n in ast.walk(child))
    return Counter(name for node in inside for name in bound_names(node))


def aliases(method: Method, instance: Receivers) -> dict[int, list[ast.Name]]:
    """Return, by the id of each ``self.F`` copied to a local, the local's reads.

    The local is bound once in the method, by ``b = self.F`` alone, and read
    at least once: every read of it is then a read of the field.
    """
    bound = bindings(method)
    found = filter(None, (_copy(node, instance) for node in ast.walk(method)))
    copies = {local: id(value) for local, value in found if bound[local] == 1}
    reads: defaultdict[int, list[ast.Name]] = defaultdict(list)
    for node in _loads(method):
        if node.id in copies:
            reads[copies[node.id]].append(node)
    return dict(reads)


def _loads(method: Method) -> list[ast.Name]:
    """Return the names ``method`` reads."""
    names = (node for node in ast.walk(method) if isinstance(node, ast.Name))
    return [node for node in names if isinstance(node.ctx, ast.Load)]


def _copy(node: ast.AST, instance: Receivers) -> tuple[str, ast.Attribute] | None:
    """Return the local and the ``self.F`` of a ``b = self.F`` statement."""
    match node:
        case (
            ast.Assign(targets=[ast.Name(id=local)], value=ast.Attribute() as value)
            | ast.AnnAssign(target=ast.Name(id=local), value=ast.Attribute() as value)
        ) if instance.field(value):
            return local, value
        case _:
            pass
    return None


def bound_names(node: ast.AST) -> list[str]:
    """Return the names ``node`` itself binds."""
    if isinstance(node, ast.Name):
        return [] if isinstance(node.ctx, ast.Load) else [node.id]
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return node.names
    if isinstance(node, ast.alias):
        return [(node.asname or node.name).partition(".")[0]]
    named = getattr(node, _BINDERS.get(type(node), ""), None)
    return [named] if isinstance(named, str) else []
