"""The per-class design rules: stateless wrappers and getter-heavy classes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Self

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.modules import Module, ModuleIndex
from oo_ratchet.core.domain.project_types import ProjectTypes
from oo_ratchet.core.domain.shape import ClassShape

from .class_values import held_as_values
from .received_classes import ReceivedClasses

type _Skips = Callable[[Module, str], bool]

_GETTER_MIN = 3
_GETTER_SHARE = 0.5


class _Exemptions:
    """Which class-rule findings a tree leaves alone.

    ``skips`` is the per-rule module skip test. A module's skip covers only a
    class the tree uses as a value (``held_as_values``): one that the tree
    names only to call ``Name.method(...)`` is reported whatever its module.

    A function bag the tree receives as a value (``ReceivedClasses``) is left
    alone in every module. For that rule ``Name().method(...)`` is a call too,
    not a use as a value.
    """

    _skips: _Skips
    _received: ReceivedClasses
    _held: frozenset[str]
    _held_bags: frozenset[str]

    def __new__(cls, index: ModuleIndex, types: ProjectTypes, skips: _Skips) -> Self:
        """Read how ``index`` uses its classes, naming them with ``types``."""
        self = super().__new__(cls)
        modules = index.modules()
        self._skips = skips
        self._received = ReceivedClasses(index, types)
        self._held = held_as_values(modules)
        self._held_bags = held_as_values(modules, self._received.spot_calls)
        return self

    def covers(self, module: Module, name: str, rule: Rules) -> bool:
        """Return whether ``rule`` is not reported for ``name`` of ``module``."""
        bag = rule is Rules.STATELESS_BAG
        if bag and self._received.receives(module, name):
            return True
        held = self._held_bags if bag else self._held
        return name in held and self._skips(module, rule)


def class_findings(
    declarations: list[Declaration], index: ModuleIndex, skips: _Skips
) -> list[Finding]:
    """Apply the class-shape rules to every class in each module of ``index``.

    A stateless class is skipped when it subclasses something (it takes part in
    an inheritance hierarchy) or when every public method it has is declared by
    an abstract class in the tree (a strategy implementing an interface).

    ``declarations`` are the project's, by which names are resolved to classes,
    and ``skips`` is the per-rule module skip test (``_Exemptions``).
    Return the class-rule findings, module by module.
    """
    exemptions = _Exemptions(index, ProjectTypes(index, declarations), skips)
    interface_methods = index.interface_methods()
    out: list[Finding] = []
    for module in index.modules():
        for shape in module.classes.values():
            if shape.is_exempt or shape.is_abstract:
                continue
            shapes = (
                _stateless(shape, interface_methods),
                _getters(shape, _GETTER_MIN, _GETTER_SHARE),
            )
            out.extend(
                module.finding(rule, Finding.Site(shape.line, shape.name), detail)
                for rule, detail in shapes
                if rule is not None and not exemptions.covers(module, shape.name, rule)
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
