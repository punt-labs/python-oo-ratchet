"""Classes too small to carry their weight: hollow classes and private bundles."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING, ClassVar, Self

from oo_ratchet.core.domain.astnames import Method, is_classvar
from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.shape import ClassShape

from .class_uses import ClassUses
from .class_work import ClassWork
from .data_inventory import DataInventory
from .middle_man import MiddleMan

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["SubScaleRules"]


class SubScaleRules:
    """Report the classes of an inventory that do not carry their weight."""

    _inventory: DataInventory
    _declared: frozenset[str]
    _uses: ClassUses

    def __new__(cls, inventory: DataInventory, index: ModuleIndex) -> Self:
        """Bind the ``inventory`` whose classes ``findings`` checks.

        ``index`` holds the scanned modules. It gives the method names the
        tree's abstract classes declare, and how the tree uses each class
        name: a class whose one method is among those names is not hollow
        unless it is only ever built and called on the spot.
        """
        self = super().__new__(cls)
        self._inventory = inventory
        self._declared = frozenset[str]().union(*index.interface_methods())
        self._uses = ClassUses(index.modules())
        return self

    def findings(self) -> list[Finding]:
        """Return class-keyed hollow-class (D9) and private-bundle (D10) findings."""
        findings: list[Finding] = []
        spots = self._spots()
        for owner in self._inventory.declarations():
            found = (
                (Rules.HOLLOW_CLASS, self._hollow(owner).detail(spots)),
                (Rules.PRIVATE_BUNDLE, _private_bundle(owner)),
            )
            findings.extend(owner.finding(rule, why) for rule, why in found if why)
        return findings

    def _hollow(self, owner: Declaration) -> HollowClass:
        return HollowClass(owner, self._declared, self._uses)

    def _spots(self) -> dict[str, str]:
        """Return each class that is only built and called on the spot, with its method.

        A class kept in a field of such a class is one too, so the classes are
        read again until a round adds none. A name two classes share is left out.
        """
        classes = list(map(self._hollow, self._inventory.declarations()))
        spots: dict[str, str] = {}
        while True:
            found = Counter(filter(all, (c.spot(spots) for c in classes)))
            names = Counter(name for name, _ in found.elements())
            grown = {name: via for name, via in found if names[name] == 1}
            if grown == spots:
                return spots
            spots = grown


class HollowClass:
    """A class that is one function: its one method, or a call it hands on.

    The class has a constructor at most and one public instance method. It is
    hollow in four cases. Every use of it in the tree builds it and calls
    the method once, so no object outlives the call, and it has no other
    method: a function written as a class (a class without a constructor is
    left to ``stateless-single-method``). Or it is used that way, with or
    without a constructor, its other methods are private and no method
    changes a field: a function and its helpers. In both cases the class is
    rewritten on paper: the public method as a function takes its own
    parameters and the constructor's, and each helper its own and the fields
    it reads. When a function of that rewrite would take more parameters than
    the ``avg_params`` target allows, the class saves its callers and helpers
    those arguments and is not hollow. A class whose methods change a field
    with helpers keeps working state in it and is not hollow either. Or, with
    no other method,
    the method takes no argument and only forwards one call to a field (the
    object is a stored call). Or, with no other method, the method calls at
    least ``HELPERS`` functions of its own module, and the same rewrite keeps
    to the target. Value and type
    declarations, interfaces and subclasses are never hollow. A class whose
    method an abstract class of the tree declares implements that interface,
    and is hollow only in the first two cases, where nothing can hold it as
    one.
    """

    HELPERS: ClassVar[int] = 2

    _owner: Declaration
    _declared: frozenset[str]
    _uses: ClassUses

    def __new__(
        cls, owner: Declaration, declared: frozenset[str], uses: ClassUses
    ) -> Self:
        """Bind the class declaration ``owner``.

        ``declared`` holds the method names the tree's abstract classes
        declare; ``uses`` counts how the tree uses each class name.
        """
        self = super().__new__(cls)
        self._owner = owner
        self._declared = declared
        self._uses = uses
        return self

    def detail(self, spots: Mapping[str, str]) -> str:
        """Return why the class is hollow, or "" when it is not.

        ``spots`` maps each class that is only built and called on the spot
        to the method its users call.
        """
        entry = self._entry()
        if entry is None:
            return ""
        return self._on_the_spot(*entry, spots) or self._hands_on(*entry)

    def spot(self, spots: Mapping[str, str]) -> tuple[str, str]:
        """Return the class name and its method when every use is on the spot.

        Two empty strings otherwise. ``spots`` is as for ``detail``.
        """
        entry = self._entry()
        if entry is None or not self._on_the_spot(*entry, spots):
            return "", ""
        return self._owner.node.name, entry[1].name

    def _entry(self) -> tuple[ClassWork, Method] | None:
        """Return the work of the class and its one public method, when it has one."""
        node = self._owner.node
        if not isinstance(node, ast.ClassDef) or self._skipped(node):
            return None
        work = ClassWork(node)
        method = work.entry()
        return None if method is None else (work, method)

    def _on_the_spot(
        self, work: ClassWork, method: Method, spots: Mapping[str, str]
    ) -> str:
        """Return the detail when every use builds the class to call ``method``."""
        name = self._owner.node.name
        kind = work.as_function()
        if not kind or self._uses.sole_method(name, spots) != method.name:
            return ""
        keepers = ", ".join(self._uses.keepers(name))
        kept = f", counting the one kept in a field of hollow {keepers}" * bool(keepers)
        return f"every use is {name}(...).{method.name}(...){kept}{kind}"

    def _hands_on(self, work: ClassWork, method: Method) -> str:
        """Return the detail when ``method``, the only one, hands its work on."""
        if not work.is_one_method() or method.name in self._declared:
            return ""
        field = MiddleMan.collaborator(method)
        if field and self._takes_nothing(method):
            return f"{method.name} only forwards one call to self.{field}"
        helpers = self._helpers(self._owner.module.tree, method)
        if len(helpers) < self.HELPERS or not work.fits_functions():
            return ""
        return f"{method.name} hands its work to module functions: " + ", ".join(
            helpers
        )

    @staticmethod
    def _takes_nothing(method: Method) -> bool:
        """Return whether ``method`` has no parameter besides its receiver."""
        args = method.args
        named = len(args.posonlyargs) + len(args.args) + len(args.kwonlyargs)
        return named == 1 and args.vararg is None and args.kwarg is None

    @staticmethod
    def _skipped(node: ast.ClassDef) -> bool:
        shape = ClassShape(node)
        return shape.is_exempt or shape.is_abstract or shape.is_subclass

    @staticmethod
    def _helpers(tree: ast.Module, method: Method) -> list[str]:
        """Return the top-level functions of ``tree`` that ``method`` calls."""
        functions = {
            n.name
            for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        called = {
            n.func.id
            for n in ast.walk(method)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        return sorted(functions & called)


_BUNDLE_LIMIT = 3


def _private_bundle(owner: Declaration) -> str:
    """Return what holds the bundle ``owner``, or "" when the class is not one.

    A private bundle is a small private class of fields only, held as a field
    by one other class. The bundle is a top-level class with a private name,
    no base, no method and at most ``_BUNDLE_LIMIT`` annotated fields. It is
    reported when one class of its module, and nothing else in the module,
    names it, and that class keeps it as a field: the fields are that class's
    own state under another name.
    """
    node = owner.node
    if not isinstance(node, ast.ClassDef) or "." in owner.symbol:
        return ""
    count = _fields(node)
    users = _users(owner, node) if 0 < count <= _BUNDLE_LIMIT else []
    if len(users) != 1 or not isinstance(users[0], ast.ClassDef):
        return ""
    holder = users[0]
    if not _holds(holder, node.name):
        return ""
    return f"{count} fields held only by {holder.name}"


def _fields(node: ast.ClassDef) -> int:
    """Return the field count of a private fields-only class, else 0."""
    private = node.name.startswith("_") and not node.name.startswith("__")
    nested = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    if not private or node.bases or any(isinstance(n, nested) for n in node.body):
        return 0
    return sum(
        isinstance(n, ast.AnnAssign) and not is_classvar(n.annotation)
        for n in node.body
    )


def _users(owner: Declaration, node: ast.ClassDef) -> list[ast.stmt]:
    """Return the other top-level statements of the module that name ``node``."""
    return [
        stmt
        for stmt in owner.module.tree.body
        if stmt is not node
        and any(isinstance(n, ast.Name) and n.id == node.name for n in ast.walk(stmt))
    ]


def _holds(holder: ast.ClassDef, name: str) -> bool:
    """Return whether ``holder`` declares a field annotated ``name``."""
    return any(
        isinstance(n, ast.AnnAssign)
        and isinstance(n.annotation, ast.Name)
        and n.annotation.id == name
        for n in holder.body
    )
