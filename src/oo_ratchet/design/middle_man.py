"""Single-call forwarding on one stored collaborator."""

from __future__ import annotations

import ast
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_setter
from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.project_types import ProjectTypes
from oo_ratchet.core.domain.protocol_imports import ProtocolImports
from oo_ratchet.core.domain.shape import ClassShape
from oo_ratchet.core.domain.type_reference import type_name

from .field_types import declared_type, direct_types


class MiddleMan:
    """Require every public method to delegate, with explicit Protocol exemptions."""

    _owner: Declaration
    _types: ProjectTypes

    def __new__(cls, owner: Declaration, types: ProjectTypes) -> Self:
        """Bind the class declaration ``owner`` and the project ``types``.

        ``types`` resolves the Protocol bases of ``owner``.
        """
        self = super().__new__(cls)
        self._owner = owner
        self._types = types
        return self

    def found(self) -> bool:
        """Return whether this class is wholly a middle man.

        Every public method forwards one call to the same field, and that
        field holds a collaborator: its declared type is a class of the tree,
        or it has none. A call on a field of any other declared type (a
        ``str``, a list, a class from outside the tree) is the class's own
        work on its data.
        """
        field = self._forwarded()
        return bool(field) and self._holds_collaborator(field) and not self._protocol()

    def _forwarded(self) -> str:
        """Return the one field every public method forwards to, else ""."""
        methods = self._methods()
        fields = {self.collaborator(m) for m in methods}
        return next(iter(fields)) if len(methods) >= 2 and len(fields) == 1 else ""

    def _holds_collaborator(self, field: str) -> bool:
        """Return whether ``field`` may hold an object of a class of the tree.

        True when the field has no declared type: the rule cannot tell, and
        reports as it did before it read types.
        """
        declared = declared_type(self._owner.node, field)
        if declared is None:
            return True
        module = self._owner.module
        return any(self._types.resolve(module, t) for t in direct_types(declared))

    def _methods(self) -> list[Method]:
        node = self._owner.node
        if not isinstance(node, ast.ClassDef):
            return []
        names = set(ClassShape(node).public_methods())
        return [
            n
            for n in node.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name in names
            and not is_setter(n)
        ]

    def _protocol(self) -> bool:
        node = self._owner.node
        if not isinstance(node, ast.ClassDef):
            return False
        aliases = ProtocolImports(self._owner.module).names()
        for base in node.bases:
            if self._marker(base, aliases):
                return True
            reference = base.value if isinstance(base, ast.Subscript) else base
            target = self._types.resolve(self._owner.module, reference)
            if target is not None and self._declares_protocol(target):
                return True
        return False

    @classmethod
    def _declares_protocol(cls, owner: Declaration) -> bool:
        if not isinstance(owner.node, ast.ClassDef):
            return False
        aliases = ProtocolImports(owner.module).names()
        return any(cls._marker(base, aliases) for base in owner.node.bases)

    @staticmethod
    def _marker(base: ast.expr, aliases: set[str]) -> bool:
        reference = base.value if isinstance(base, ast.Subscript) else base
        return isinstance(reference, (ast.Name, ast.Attribute)) and (
            type_name(reference) in aliases
        )

    @classmethod
    def collaborator(cls, method: Method) -> str:
        """Return the ``self`` field ``method`` only forwards one call to, else ""."""
        body = cls._body(method)
        if len(body) != 1 or not isinstance(body[0], (ast.Return, ast.Expr)):
            return ""
        value = body[0].value
        if isinstance(value, ast.Await):
            value = value.value
        if isinstance(value, ast.Call):
            return cls._receiver(value)
        return ""

    @staticmethod
    def _body(method: Method) -> list[ast.stmt]:
        first = method.body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            return method.body[1:]
        return method.body

    @classmethod
    def _receiver(cls, call: ast.Call) -> str:
        if sum(isinstance(n, ast.Call) for n in ast.walk(call)) != 1:
            return ""
        return cls._field(call.func)

    @staticmethod
    def _field(node: ast.expr) -> str:
        if not isinstance(node, ast.Attribute) or not isinstance(
            node.value, ast.Attribute
        ):
            return ""
        collaborator = node.value
        if isinstance(collaborator.value, ast.Name) and collaborator.value.id == "self":
            return collaborator.attr
        return ""
