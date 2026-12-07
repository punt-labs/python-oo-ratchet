"""The per-class design rules: stateless wrappers and getter-heavy classes."""

from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar, Self

from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.modules import Module
from oo_ratchet.core.domain.shape import ClassShape


class ClassRules:
    """Apply the class-shape rules to every class in one module.

    A stateless class is skipped when it subclasses something (it takes part in
    an inheritance hierarchy) or when every public method it has is declared by
    an abstract class in the tree (a strategy implementing an interface).
    """

    GETTER_MIN: ClassVar[int] = 3
    GETTER_SHARE: ClassVar[float] = 0.5

    _interfaces: tuple[frozenset[str], ...]
    _skips: Callable[[Module, str], bool]

    def __new__(
        cls,
        interface_methods: tuple[frozenset[str], ...],
        skips: Callable[[Module, str], bool],
    ) -> Self:
        """Hold the interface method sets and the per-rule module skip test."""
        self = super().__new__(cls)
        self._interfaces = interface_methods
        self._skips = skips
        return self

    def findings(self, module: Module) -> list[Finding]:
        """Return the class-rule findings for ``module``."""
        out: list[Finding] = []
        for shape in module.classes.values():
            if shape.is_exempt or shape.is_abstract:
                continue
            shapes = (
                _stateless(shape, self._interfaces),
                _getters(shape, self.GETTER_MIN, self.GETTER_SHARE),
            )
            for rule, detail in shapes:
                if rule is not None and not self._skips(module, rule):
                    out.append(
                        module.finding(
                            rule, Finding.Site(shape.line, shape.name), detail
                        )
                    )
        return out


def _stateless(
    shape: ClassShape, interfaces: tuple[frozenset[str], ...]
) -> tuple[Rules | None, str]:
    """Return the stateless rule ``shape`` breaks, if any, and its detail."""
    methods = shape.namespace_methods()
    if not methods:
        return None, ""
    if any(iface.issuperset(methods) for iface in interfaces):
        return None, ""
    listed = _listed(methods)
    if len(methods) == 1:
        return Rules.STATELESS_SINGLE, f"only public method: {listed}"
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
