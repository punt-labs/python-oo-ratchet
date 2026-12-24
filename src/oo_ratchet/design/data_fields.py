"""Declared fields and public behavior of syntactic project classes."""

from __future__ import annotations

import ast
from typing import Self, cast

from oo_ratchet.core.domain.astnames import (
    is_classvar,
    is_property,
    is_setter,
    name_of,
    slot_names,
)
from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.interface_class import InterfaceClass
from oo_ratchet.core.domain.state import StateProbe

from .syntax_nodes import functions_in, of_kind, self_attributes


def field_annotations(node: ast.ClassDef) -> list[ast.AnnAssign]:
    """Return the annotations in the body of ``node`` that declare a field.

    One marked ``ClassVar`` or ``Final`` declares a class variable or a constant.
    """
    annotated = of_kind(node.body, ast.AnnAssign)
    return [n for n in annotated if not is_classvar(n.annotation)]


def annotated_fields(node: ast.ClassDef) -> set[str]:
    """Return the names of the fields the body of ``node`` annotates."""
    targets = [n.target for n in field_annotations(node)]
    return {t.id for t in of_kind(targets, ast.Name)}


class DataFields:
    """Collect annotations, literal slots and direct instance-field writes."""

    _node: ast.ClassDef
    _owner: Declaration

    def __new__(cls, owner: Declaration) -> Self:
        """Bind the class declaration ``owner`` whose field names ``names`` returns."""
        self = super().__new__(cls)
        self._owner = owner
        self._node = cast("ast.ClassDef", owner.node)
        return self

    def names(self) -> frozenset[str]:
        """Return concrete field names, excluding ClassVar and Final constants."""
        return frozenset(
            annotated_fields(self._node)
            | (slot_names(self._node) or set())
            | self._attrs_fields()
            | self._instance_fields()
        )

    def _instance_fields(self) -> set[str]:
        nodes = [
            n
            for method in functions_in(self._node.body)
            for n in FunctionShape(
                Declaration(self._owner.module, method, method.name, "method")
            ).nodes()
        ]
        return {n.attr for n in self_attributes(nodes) if isinstance(n.ctx, ast.Store)}

    def interface(self) -> bool:
        """Return whether the class is a Protocol or ABC, which cannot take behavior."""
        return InterfaceClass(self._owner.module, self._node).found

    def data_only(self) -> bool:
        """Return whether a data declaration exposes no public behavior."""
        return self._data_declaration() and not any(
            self._public_behavior(n) for n in self._node.body
        )

    @staticmethod
    def _public_behavior(node: ast.stmt) -> bool:
        return (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and (not node.name.startswith("_") or node.name == "__call__")
            and not is_property(node)
            and not is_setter(node)
        )

    def _data_declaration(self) -> bool:
        marked = any(
            name_of(d) in {"dataclass", "define", "frozen", "attrs", "s"}
            for d in self._node.decorator_list
        )
        named = any(name_of(b) == "NamedTuple" for b in self._node.bases)
        return bool(marked or named or StateProbe.declares_slots(self._node))

    def _attrs_fields(self) -> set[str]:
        return {
            target.id
            for n in of_kind(self._node.body, ast.Assign)
            if isinstance(n.value, ast.Call)
            and name_of(n.value.func) in {"field", "ib", "attrib"}
            for target in of_kind(n.targets, ast.Name)
        }
