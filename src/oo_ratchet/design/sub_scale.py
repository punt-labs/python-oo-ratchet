"""Classes too small to carry their weight: hollow classes and private bundles."""

from __future__ import annotations

import ast
from typing import ClassVar, Self

from oo_ratchet.core.domain.astnames import (
    Method,
    is_classvar,
    is_property,
    is_static_or_class,
)
from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.shape import ClassShape

from .class_uses import ClassUses
from .data_inventory import DataInventory
from .middle_man import MiddleMan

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
        for owner in self._inventory.declarations():
            found = (
                (Rules.HOLLOW_CLASS, self._hollow(owner).detail()),
                (Rules.PRIVATE_BUNDLE, PrivateBundle(owner).detail()),
            )
            findings.extend(owner.finding(rule, why) for rule, why in found if why)
        return findings

    def _hollow(self, owner: Declaration) -> HollowClass:
        return HollowClass(owner, self._declared, self._uses)


class HollowClass:
    """A class that is one function: its one method, or a call it hands on.

    The class has a constructor at most and one public instance method. It is
    hollow in four cases. Every use of it in the tree builds it and calls
    the method once, so no object outlives the call, and it has no other
    method: a function written as a class (a class without a constructor is
    left to ``stateless-single-method``). Or it is used that way, with or
    without a constructor, its other
    methods are private, it holds at most ``FIELDS`` field and no method
    changes it: a function and its helpers, with the field as their argument.
    A class whose methods change a field keeps working state, and one whose
    methods share several fields saves each of them those arguments; neither
    is hollow. Or, with no other method,
    the method takes no argument and only forwards one call to a field (the
    object is a stored call). Or, with no other method, the method calls at
    least ``HELPERS`` functions of its own module. Value and type
    declarations, interfaces and subclasses are never hollow. A class whose
    method an abstract class of the tree declares implements that interface,
    and is hollow only in the first two cases, where nothing can hold it as
    one.
    """

    HELPERS: ClassVar[int] = 2
    FIELDS: ClassVar[int] = 1
    _BUILDERS: ClassVar[frozenset[str]] = frozenset(
        {"__init__", "__new__", "__post_init__"}
    )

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

    def detail(self) -> str:
        """Return why the class is hollow, or "" when it is not."""
        method = self._entry()
        if method is None:
            return ""
        return self._on_the_spot(method) or self._hands_on(method)

    def _on_the_spot(self, method: Method) -> str:
        """Return the detail when every use builds the class to call ``method``."""
        name = self._owner.node.name
        if self._uses.sole_method(name) != method.name:
            return ""
        use = f"every use is {name}(...).{method.name}(...)"
        if len(self._methods()) == 1:
            return f"{use}: a function" if self._has_builder() else ""
        if len(self._fields()) > self.FIELDS or self._keeps_state():
            return ""
        return f"{use} and no method changes a field: a function and its helpers"

    def _hands_on(self, method: Method) -> str:
        """Return the detail when ``method``, the only one, hands its work on."""
        if len(self._methods()) != 1 or method.name in self._declared:
            return ""
        field = MiddleMan.collaborator(method)
        if field and self._takes_nothing(method):
            return f"{method.name} only forwards one call to self.{field}"
        helpers = self._helpers(method)
        if len(helpers) < self.HELPERS:
            return ""
        return f"{method.name} hands its work to module functions: " + ", ".join(
            helpers
        )

    def _methods(self) -> list[Method]:
        """Return the methods of the class other than its constructor."""
        node = self._owner.node
        if not isinstance(node, ast.ClassDef) or self._skipped(node):
            return []
        return [
            n
            for n in node.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name not in self._BUILDERS
        ]

    def _entry(self) -> Method | None:
        """Return the one public instance method, when every other is private."""
        methods = self._methods()
        public = [m for m in methods if not m.name.startswith("_")]
        if len(public) != 1 or any(m.name.startswith("__") for m in methods):
            return None
        only = public[0]
        return None if is_property(only) or is_static_or_class(only) else only

    def _fields(self) -> set[str]:
        """Return the fields the class declares or its constructor assigns."""
        body = getattr(self._owner.node, "body", [])
        declared = {
            n.target.id
            for n in body
            if isinstance(n, ast.AnnAssign)
            and isinstance(n.target, ast.Name)
            and not is_classvar(n.annotation)
        }
        builders = [n for n in body if getattr(n, "name", "") in self._BUILDERS]
        nodes = [n for builder in builders for n in ast.walk(builder)]
        stored = [n for n in nodes if isinstance(n, ast.Attribute)]
        return declared | {n.attr for n in stored if self._changes(n)}

    def _keeps_state(self) -> bool:
        """Return whether a method other than the constructor changes a field."""
        return any(self._changes(n) for m in self._methods() for n in ast.walk(m))

    @classmethod
    def _changes(cls, node: ast.AST) -> bool:
        """Return whether ``node`` assigns, deletes or calls into a field.

        A call counts when its result is dropped: ``self._seen.add(x)``.
        """
        if isinstance(node, ast.Expr):
            func = getattr(node.value, "func", None)
            return cls._is_field(getattr(func, "value", None))
        stored = isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del))
        target = node.value if isinstance(node, ast.Subscript) else node
        return stored and cls._is_field(target)

    @staticmethod
    def _is_field(node: object) -> bool:
        """Return whether ``node`` is ``self.<name>``."""
        owner = node.value if isinstance(node, ast.Attribute) else None
        return isinstance(owner, ast.Name) and owner.id == "self"

    def _has_builder(self) -> bool:
        """Return whether the class defines a constructor, so it holds state."""
        body = getattr(self._owner.node, "body", [])
        return any(getattr(n, "name", "") in self._BUILDERS for n in body)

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

    def _helpers(self, method: Method) -> list[str]:
        """Return the functions of the class's module that ``method`` calls."""
        functions = {
            n.name
            for n in self._owner.module.tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        called = {
            n.func.id
            for n in ast.walk(method)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        return sorted(functions & called)


class PrivateBundle:
    """A small private class of fields only, held as a field by one other class.

    The bundle is a top-level class with a private name, no base, no method and
    at most ``LIMIT`` annotated fields. It is reported when one class of its
    module, and nothing else in the module, names it, and that class keeps it
    as a field: the fields are that class's own state under another name.
    """

    LIMIT: ClassVar[int] = 3

    _owner: Declaration

    def __new__(cls, owner: Declaration) -> Self:
        """Bind the class declaration ``owner``."""
        self = super().__new__(cls)
        self._owner = owner
        return self

    def detail(self) -> str:
        """Return what holds the bundle, or "" when the class is not one."""
        node = self._owner.node
        if not isinstance(node, ast.ClassDef) or "." in self._owner.symbol:
            return ""
        count = self._fields(node)
        users = self._users(node) if 0 < count <= self.LIMIT else []
        if len(users) != 1 or not isinstance(users[0], ast.ClassDef):
            return ""
        holder = users[0]
        if not self._holds(holder, node.name):
            return ""
        return f"{count} fields held only by {holder.name}"

    @staticmethod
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

    def _users(self, node: ast.ClassDef) -> list[ast.stmt]:
        """Return the other top-level statements of the module that name ``node``."""
        return [
            stmt
            for stmt in self._owner.module.tree.body
            if stmt is not node
            and any(
                isinstance(n, ast.Name) and n.id == node.name for n in ast.walk(stmt)
            )
        ]

    @staticmethod
    def _holds(holder: ast.ClassDef, name: str) -> bool:
        """Return whether ``holder`` declares a field annotated ``name``."""
        return any(
            isinstance(n, ast.AnnAssign)
            and isinstance(n.annotation, ast.Name)
            and n.annotation.id == name
            for n in holder.body
        )
