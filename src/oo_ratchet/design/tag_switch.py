"""Literal and enum-member-form dispatch, without value or flow inference."""

from __future__ import annotations

import ast

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.function_shape import FunctionShape


def has_tag_switch(owner: Declaration) -> bool:
    """Recognize three comparison arms on one syntactically identical reference.

    Check only the body of the function ``owner`` declares, not nested
    declarations.
    """
    shape = FunctionShape(owner)
    return any(_dispatch(n) for n in shape.nodes()) or any(
        _guards(block) for block in shape.blocks()
    )


def _guards(block: list[ast.stmt]) -> bool:
    return _run([_guard(statement) for statement in block])


def _run(arms: list[set[str]]) -> bool:
    common: set[str] = set()
    count = 0
    for targets in arms:
        overlap = common & targets
        if overlap:
            common = overlap
            count += 1
        else:
            common = targets
            count = 1
        if count >= 3 and common:
            return True
    return False


def _guard(node: ast.stmt) -> set[str]:
    if not isinstance(node, ast.If) or node.orelse:
        return set()
    if node.body and isinstance(node.body[-1], (ast.Return, ast.Raise)):
        return _comparison(node.test)
    return set()


def _dispatch(node: ast.AST) -> bool:
    if isinstance(node, ast.If):
        return _chain(node)
    if isinstance(node, ast.Match):
        return (
            bool(_reference(node.subject))
            and sum(_pattern(case.pattern) for case in node.cases) >= 3
        )
    return False


def _chain(node: ast.If) -> bool:
    arms: list[set[str]] = []
    current: ast.If | None = node
    while current is not None:
        arms.append(_comparison(current.test))
        tail = current.orelse
        current = tail[0] if len(tail) == 1 and isinstance(tail[0], ast.If) else None
    return _run(arms)


def _comparison(node: ast.expr) -> set[str]:
    if not isinstance(node, ast.Compare) or len(node.ops) != 1:
        return set()
    if not isinstance(node.ops[0], ast.Eq):
        return set()
    left, right = node.left, node.comparators[0]
    return {
        reference
        for target, value in ((left, right), (right, left))
        if (reference := _reference(target)) and _literal(value)
    }


def _reference(node: ast.expr) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return ""
    return ".".join([node.id, *reversed(parts)])


def _literal(node: ast.expr) -> bool:
    if isinstance(node, ast.Attribute):
        return bool(_reference(node))
    try:
        ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError):
        return False
    return True


def _pattern(node: ast.pattern) -> bool:
    if isinstance(node, ast.MatchValue):
        return _literal(node.value)
    if isinstance(node, ast.MatchSingleton):
        return True
    return isinstance(node, ast.MatchOr) and all(_pattern(p) for p in node.patterns)
