"""Advisory Tier 0 ceilings using existing code-line and complexity measures."""

from __future__ import annotations

import ast

from oo_ratchet.core.domain.complexity import cyclomatic_complexity
from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.modules import Module
from oo_ratchet.core.domain.shape import ClassShape
from oo_ratchet.oo.code_lines import CodeLines

_CAPS = {"methods": 25, "params": 5, "complexity": 10}


def size_findings(
    modules: list[Module], declarations: list[Declaration]
) -> list[Finding]:
    """Check modules, classes and signatures regardless of layer.

    ``modules`` are measured by code lines, and the classes and signatures
    among ``declarations`` by methods, parameters and complexity.
    The exceeded measures of one symbol are joined in one finding.
    """
    return [f for m in modules for f in _module(m)] + [
        f for d in declarations for f in _declaration(d)
    ]


def _module(module: Module) -> list[Finding]:
    count = _lines(module)
    if count <= 400:
        return []
    return [
        module.finding(
            Rules.SIZE_CAP,
            Finding.Site(1, "<module>"),
            f"module_size={count} > 400",
        )
    ]


def _lines(module: Module) -> int:
    try:
        text = module.path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return 0
    return CodeLines(text, module.tree).count


def _declaration(owner: Declaration) -> list[Finding]:
    measures = _measures(owner)
    details = [
        f"{name}={value} > {_CAPS[name]}"
        for name, value in measures.items()
        if value > _CAPS[name]
    ]
    return [owner.finding(Rules.SIZE_CAP, "; ".join(details))] if details else []


def _measures(owner: Declaration) -> dict[str, int]:
    if isinstance(owner.node, ast.ClassDef):
        return {"methods": len(ClassShape(owner.node).method_names())}
    return {
        "params": _parameters(owner),
        "complexity": cyclomatic_complexity(owner.node),
    }


def _parameters(owner: Declaration) -> int:
    if isinstance(owner.node, ast.ClassDef):
        return 0
    args = owner.node.args
    count = len(args.posonlyargs) + len(args.args) + len(args.kwonlyargs)
    return count - (owner.receiver is not None)
