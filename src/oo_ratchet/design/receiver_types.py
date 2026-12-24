"""The three permitted statement patterns for receiver types."""

from __future__ import annotations

import ast
from collections import Counter

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.project_types import ProjectTypes
from oo_ratchet.core.domain.receiver_bindings import receiver_binding_counts


def known_receivers(owner: Declaration, types: ProjectTypes) -> dict[str, Declaration]:
    """Match annotations and single direct constructors; discard repeated writes.

    The annotations of the function declaration ``owner`` resolve against the
    project ``types``. Return explicit receiver types only, with no ordering
    or propagation.
    """
    writes = receiver_binding_counts(owner)
    candidates = _candidates(owner, types, writes)
    return {
        name: target
        for name, target in candidates.items()
        if target is not None and writes[name] == 1
    }


def _candidates(
    owner: Declaration, types: ProjectTypes, bindings: Counter[str]
) -> dict[str, Declaration | None]:
    shape = FunctionShape(owner)
    candidates = {
        a.arg: types.resolve(owner.module, a.annotation) for a in shape.parameters()
    }
    for node in shape.nodes():
        candidate = _statement(node, bindings)
        if candidate is not None:
            name, annotation = candidate
            candidates[name] = types.resolve(owner.module, annotation)
    return candidates


def _statement(node: ast.AST, bindings: Counter[str]) -> tuple[str, ast.expr] | None:
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return node.target.id, node.annotation
    if (
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and not bindings[node.value.func.id]
    ):
        return node.targets[0].id, node.value.func
    return None
