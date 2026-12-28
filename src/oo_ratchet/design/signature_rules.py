"""The rules that read one function: its signature, tag dispatch and loops."""

from __future__ import annotations

import ast

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.quoted import expression_in
from oo_ratchet.core.domain.type_reference import type_name

from .loop_pipeline import loop_pipeline_findings
from .tag_switch import has_tag_switch


def signature_findings(
    declarations: list[Declaration],
    layers: dict[str, str | None],
    constructors: frozenset[tuple[str, str]],
) -> list[Finding]:
    """Return at most one finding per rule and function of ``declarations``.

    ``layers`` holds the layer of each module key. The primitive check covers
    the domain only and counts the parameters that have no default, but for a
    keyword-only ``bool``: an option, a flag and a fallback value are not the
    data a type would hold.
    The tag switch check exempts the adapters.
    ``constructors`` holds the key of each constructor the primitive check
    reads as it reads a public signature.
    The loop check covers every layer.
    """
    return loop_pipeline_findings(declarations) + [
        finding
        for owner in declarations
        if owner.kind != "class"
        for finding in _function(owner, layers, constructor=owner.key in constructors)
    ]


def _function(
    owner: Declaration, layers: dict[str, str | None], *, constructor: bool
) -> list[Finding]:
    findings: list[Finding] = []
    layer = layers.get(owner.module.key)
    if (constructor or _public(owner)) and (not layers or layer == "domain"):
        count = sum(_primitive(a.annotation) for a in _parameters(owner))
        if count >= 3:
            findings.append(
                owner.finding(Rules.PRIMITIVE_PARAMS, f"primitive parameters={count}")
            )
    if layer != "adapters" and has_tag_switch(owner):
        findings.append(
            owner.finding(Rules.TAG_SWITCH, "three or more arms dispatch on one tag")
        )
    return findings


def _public(owner: Declaration) -> bool:
    return owner.kind in {"function", "method"} and not any(
        part.startswith("_") for part in owner.symbol.split(".")
    )


def _parameters(owner: Declaration) -> list[ast.arg]:
    shape = FunctionShape(owner)
    left_out = [owner.receiver, *filter(_flag, shape.keyword_only())]
    return [p for p in shape.required() if not any(p is other for other in left_out)]


def _flag(parameter: ast.arg) -> bool:
    """Return whether ``parameter`` is annotated ``bool``, quoted or not."""
    note = parameter.annotation
    return note is not None and _type(note) == "bool"


def _primitive(annotation: ast.expr | None) -> bool:
    primitives = {"str", "int", "float", "bool", "dict"}
    return annotation is None or _type(annotation) in primitives


def _type(annotation: ast.expr) -> str:
    """Return the type ``annotation`` names, quoted or not, else ""."""
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        body = expression_in(annotation.value)
        return "" if body is None else _type(body)
    if isinstance(annotation, ast.Subscript):
        annotation = annotation.value
    return type_name(annotation)
