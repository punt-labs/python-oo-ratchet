"""One class cut into several subclasses, each built for one call."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.astnames import is_property, name_of
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.shape import ClassShape
from oo_ratchet.oo.thresholds import OO_METRICS

from .class_uses import ClassUses
from .class_work import ClassWork
from .syntax_nodes import functions_in

if TYPE_CHECKING:
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["split_class_findings"]

SIBLINGS = 2
"""How many subclasses of one base must be built for one call to report them."""

NAMED = 3
"""How many of the other subclasses a finding names before it counts the rest."""

type _Class = tuple[Declaration, ast.ClassDef]


def split_class_findings(
    declarations: list[Declaration], uses: ClassUses, types: ProjectTypes
) -> list[Finding]:
    """Return a split-class finding for each subclass that is one method of its base.

    A base class among ``declarations`` has at least ``SIBLINGS`` direct
    subclasses whose body defines one method, a public instance method, and
    every use of each that ``uses`` records builds it and calls that
    method once, on the spot. Nothing names the base but the class statements
    that inherit from it, so nothing holds a subclass as the base type: the
    subclasses are the methods of one class. A subclass that is used another way, that
    defines any other method (it holds work of its own), or that overrides a
    method of the base, is not counted. Nothing is reported when
    the base module could not take the subclasses of other modules within the
    ``module_size`` target. ``types`` resolves the base of a subclass through
    the imports of its module. A class whose name another class of the tree
    shares is neither a base nor a subclass here.
    """
    classes = _classes(declarations)
    families: dict[str, list[_Class]] = {}
    for sub in classes.values():
        base = _base(sub, classes, types)
        if base is not None and _is_one_call(sub[1], base[1], uses):
            families.setdefault(base[1].name, []).append(sub)
    return [
        owner.finding(Rules.SPLIT_CLASS, _detail(node.name, members, name))
        for name, members in families.items()
        if _is_split(classes[name], members, uses)
        for owner, node in members
    ]


def _classes(declarations: list[Declaration]) -> dict[str, _Class]:
    """Return the classes among ``declarations`` whose name no other class has."""
    found = [(o, o.node) for o in declarations if isinstance(o.node, ast.ClassDef)]
    named = Counter(node.name for _, node in found)
    return {node.name: (o, node) for o, node in found if named[node.name] == 1}


def _base(
    sub: _Class, classes: dict[str, _Class], types: ProjectTypes
) -> _Class | None:
    """Return the class of ``classes`` that is the one base of ``sub``, or None.

    None when ``types`` resolves the base to no class of the tree or to
    another one: a class from outside the tree may have the same name. A
    base with type arguments is resolved without them: ``Box[int]`` is ``Box``.
    """
    owner, node = sub
    base = classes.get(_base_name(node))
    written = node.bases[0] if base else None
    plain = written.value if isinstance(written, ast.Subscript) else written
    named = types.resolve(owner.module, plain)
    return base if base is not None and named is base[0] else None


def _base_name(node: ast.ClassDef) -> str:
    """Return the one base of ``node``, or "" when it has none or several."""
    if len(node.bases) != 1 or node.keywords:
        return ""
    return name_of(node.bases[0]) or ""


def _is_one_call(node: ast.ClassDef, base: ast.ClassDef, uses: ClassUses) -> bool:
    """Return whether every use of ``node`` builds it to call its one method.

    ``node`` is a subclass of ``base``. A value or type declaration, an
    interface, a class whose body defines anything but one public instance
    method (a constructor, a private helper, a second method of any kind) and
    one that overrides a method of ``base`` (the base then calls into it) are
    not.
    """
    shape = ClassShape(node)
    method = ClassWork(node).entry()
    alone = len(functions_in(node.body)) == 1
    if method is None or not alone or shape.is_exempt or shape.is_abstract:
        return False
    use = method.name if is_property(method) else f"{method.name}(...)"
    return not _overrides(node, base) and uses.sole_method(node.name, {}) == use


def _overrides(node: ast.ClassDef, base: ast.ClassDef) -> bool:
    """Return whether ``node`` defines a method ``base`` defines, constructors aside."""
    mine, given = ({m.name for m in functions_in(c.body)} for c in (node, base))
    return bool((mine & given) - ClassWork.BUILDERS)


def _is_split(base: _Class, members: list[_Class], uses: ClassUses) -> bool:
    """Return whether ``members`` are ``base`` cut into several classes.

    ``members`` are the subclasses of ``base`` built for one call. The base
    is a plain class that the tree names only as a base, and its module has
    room for the members.
    """
    owner, node = base
    shape = ClassShape(node)
    plain = not (shape.is_exempt or shape.is_abstract)
    several = len(members) >= SIBLINGS
    alone = several and plain and uses.is_only_a_base(node.name)
    return alone and _fits(owner, members)


def _fits(base: Declaration, members: list[_Class]) -> bool:
    """Return whether the module of ``base`` can take ``members`` of other modules.

    The module with their code lines added must meet the ``module_size``
    target. Members already in that module add nothing.
    """
    away = [(o, node) for o, node in members if o.module.key != base.module.key]
    moved = sum(owner.module.definition_lines(node) for owner, node in away)
    size = OO_METRICS.metric("module_size")
    return not moved or size.meets(base.module.code_lines() + moved)


def _detail(name: str, members: list[_Class], base: str) -> str:
    """Return what the finding for the member ``name`` says of the others."""
    others = sorted(node.name for _, node in members if node.name != name)
    more = len(others) - NAMED
    parts = [*others[:NAMED], *([f"{more} more"] if more > 0 else [])]
    listed = " and ".join(filter(None, (", ".join(parts[:-1]), parts[-1])))
    verb = "is" if len(others) == 1 else "are"
    return (
        f"built for one call, as {verb} {listed} under {base}: "
        "one class with a method each"
    )
