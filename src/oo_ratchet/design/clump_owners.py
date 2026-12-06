"""Independent class families and concrete signatures for data clumps."""

from __future__ import annotations

import ast
from typing import Self

from oo_ratchet.core.domain.astnames import name_of
from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.function_shape import FunctionShape

from .data_fields import DataFields
from .data_inventory import DataInventory


class ClumpOwners:
    """Keep name sets separate while assigning methods to their lexical class."""

    _inventory: DataInventory

    def __new__(cls, inventory: DataInventory) -> Self:
        """Read declarations from ``inventory``."""
        self = super().__new__(cls)
        self._inventory = inventory
        return self

    def entries(
        self,
    ) -> list[tuple[Declaration, frozenset[str], tuple[str, str]]]:
        """Return concrete declarations, their name sets and independent families."""
        declarations = self._inventory.declarations()
        classes = {d.key: d for d in declarations if d.kind == "class"}
        entries: list[tuple[Declaration, frozenset[str], tuple[str, str]]] = []
        for owner in declarations:
            parent = self._parent(owner, classes)
            if owner.eligible and not self._excluded(owner, parent):
                family = (owner.module.key, (parent or owner).symbol)
                entries.append((owner, self._names(owner), family))
        return entries

    @staticmethod
    def _parent(
        owner: Declaration, classes: dict[tuple[str, str], Declaration]
    ) -> Declaration | None:
        module_key, symbol = owner.key
        if owner.kind == "class":
            return None
        prefix = symbol.rpartition(".")[0]
        while prefix:
            parent = classes.get((module_key, prefix))
            if parent is not None:
                return parent
            prefix = prefix.rpartition(".")[0]
        return None

    @staticmethod
    def _excluded(owner: Declaration, parent: Declaration | None) -> bool:
        if isinstance(owner.node, ast.ClassDef):
            return False
        if any(name_of(d) == "overload" for d in owner.node.decorator_list):
            return True
        return (
            parent is not None
            and isinstance(parent.node, ast.ClassDef)
            and any(name_of(b) == "Protocol" for b in parent.node.bases)
        )

    @staticmethod
    def _names(owner: Declaration) -> frozenset[str]:
        if owner.kind == "class":
            return DataFields(owner).names()
        return frozenset(
            a.arg
            for a in FunctionShape(owner).parameters()
            if a.arg not in {"self", "cls"}
        )
