"""Public module functions whose explicit types place them on a project class."""

from __future__ import annotations

import ast

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.project_types import ProjectTypes
from oo_ratchet.core.domain.shape import ClassShape

from .data_fields import DataFields
from .placement import Placement
from .receiver_types import known_receivers


def _uses(function: ast.AST, name: str) -> bool:
    """Return whether ``function`` reads or writes a member of the name ``name``.

    Nested functions and lambdas count: they use the same parameter.
    """
    members = (n.value for n in ast.walk(function) if isinstance(n, ast.Attribute))
    return any(isinstance(v, ast.Name) and v.id == name for v in members)


def misplaced_findings(
    declarations: list[Declaration], types: ProjectTypes, places: Placement
) -> list[Finding]:
    """Recognize class-centric signatures, excluding explicitly named factories.

    A first parameter places a function on its class only when the function
    uses a member of it and the class is not an interface.

    Check the functions among ``declarations``. ``types`` resolves a
    function's annotations and receivers to classes; ``places`` says whether a
    function could move to a class's module. Return findings only for public,
    non-factory module functions.
    """
    return [
        owner.finding(
            Rules.MISPLACED_FUNCTION,
            "signature and field reads belong on a project class",
        )
        for owner in declarations
        if owner.kind == "function"
        and owner.eligible
        and not owner.node.name.startswith(("_", "create_"))
        and _placed(owner, types, places)
    ]


def _placed(owner: Declaration, types: ProjectTypes, places: Placement) -> bool:
    if not isinstance(owner.node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    positional = owner.node.args.posonlyargs + owner.node.args.args
    if positional and _owns(owner, positional[0], types, places):
        return True
    result = types.resolve(owner.module, owner.node.returns)
    if result is None:
        return False
    reads = FunctionShape(owner).reads()
    placed = any(
        target == result and DataFields(result).names() & reads.get(name, set())
        for name, target in known_receivers(owner, types).items()
    )
    return placed and places.allows(owner, result)


def _owns(
    owner: Declaration, first: ast.arg, types: ProjectTypes, places: Placement
) -> bool:
    """Return whether the class of the parameter ``first`` could hold ``owner``.

    It could when it is a project class that is not an interface, the
    function uses a field or method of the parameter, and the function
    could move to its module. A function that only passes the parameter on has
    nothing the class would own.
    """
    target = types.resolve(owner.module, first.annotation)
    if target is None or not isinstance(target.node, ast.ClassDef):
        return False
    if not _uses(owner.node, first.arg) or ClassShape(target.node).is_abstract:
        return False
    return places.allows(owner, target)
