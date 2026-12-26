"""The per-class design rules: stateless wrappers and getter-heavy classes."""

from __future__ import annotations

from collections.abc import Callable

from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.modules import Module
from oo_ratchet.core.domain.shape import ClassShape

from .class_values import held_as_values
from .handed_on import handed_on

_GETTER_MIN = 3
_GETTER_SHARE = 0.5


def class_findings(
    modules: list[Module],
    interface_methods: tuple[frozenset[str], ...],
    skips: Callable[[Module, str], bool],
) -> list[Finding]:
    """Apply the class-shape rules to every class in each of ``modules``.

    A stateless class is skipped when it subclasses something (it takes part in
    an inheritance hierarchy) or when every public method it has is declared by
    an abstract class in the tree (a strategy implementing an interface).

    ``interface_methods`` holds the interface method sets and ``skips`` is the
    per-rule module skip test. A module's skip covers only a class the tree
    uses as a value (``held_as_values``): one that the tree names only to
    call ``Name.method(...)`` is reported whatever its module. A class with
    several methods that the tree hands to other code (``handed_on``) is an
    object with behaviour in every module, and is not a function bag.
    Return the class-rule findings, module by module.
    """
    held = held_as_values(modules)
    objects = handed_on(modules)
    out: list[Finding] = []
    for module in modules:
        for shape in module.classes.values():
            if shape.is_exempt or shape.is_abstract:
                continue
            shapes = (
                _stateless(shape, interface_methods, objects),
                _getters(shape, _GETTER_MIN, _GETTER_SHARE),
            )
            out.extend(
                module.finding(rule, Finding.Site(shape.line, shape.name), detail)
                for rule, detail in shapes
                if rule is not None and not (shape.name in held and skips(module, rule))
            )
    return out


def _stateless(
    shape: ClassShape, interfaces: tuple[frozenset[str], ...], objects: frozenset[str]
) -> tuple[Rules | None, str]:
    """Return the stateless rule ``shape`` breaks, if any, and its detail.

    ``objects`` holds the class names the tree hands to other code: a class
    of several methods among them is no function bag.
    """
    methods = shape.namespace_methods()
    if not methods:
        return None, ""
    if any(iface.issuperset(methods) for iface in interfaces):
        return None, ""
    listed = _listed(methods)
    if len(methods) == 1:
        return Rules.STATELESS_SINGLE, f"only public method: {listed}"
    if shape.name in objects:
        return None, ""
    return Rules.STATELESS_BAG, f"{len(methods)} public methods: {listed}"


def _listed(methods: list[str]) -> str:
    """Return the first four method names, with an ellipsis when there are more."""
    return ", ".join(methods[:4]) + (", ..." if len(methods) > 4 else "")


def _getters(shape: ClassShape, minimum: int, share: float) -> tuple[Rules | None, str]:
    """Return the getter-heavy rule when ``shape`` crosses both thresholds."""
    getters = shape.accessors()
    members = shape.public_members()
    if len(getters) < minimum or len(getters) < members * share:
        return None, ""
    return Rules.GETTER_HEAVY, (
        f"{len(getters)} of {members} public members only return a field"
    )
