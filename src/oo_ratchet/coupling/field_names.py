"""Name the field of a class that one attribute access reads or writes."""

from __future__ import annotations

import ast
from typing import Self

from .local_names import aliases
from .receivers import self_field


class FieldNames:
    """The fields of one class, those packed in a bundle included.

    ``self.x`` is the field ``x``. So is ``self.F.x``, and ``b.x`` for a local
    ``b = self.F``, when ``F`` holds a bundle with the field ``x``: the name is
    the one the field would have on the class itself.
    """

    _held: dict[str, tuple[str, ...]]
    _copies: dict[int, str]

    def __new__(cls, node: ast.ClassDef, held: dict[str, tuple[str, ...]]) -> Self:
        """Read the local aliases of the bundle fields ``held`` in ``node``."""
        self = super().__new__(cls)
        self._held = held
        self._copies = cls._alias_reads(node, held) if held else {}
        return self

    def of(self, node: ast.expr) -> str:
        """Return the field the attribute access ``node`` names, else ""."""
        if not isinstance(node, ast.Attribute):
            return ""
        names: list[str] = []
        owner: ast.expr = node
        while isinstance(owner, ast.Attribute):
            names.append(owner.attr)
            owner = owner.value
        if id(owner) in self._copies:
            names.append(self._copies[id(owner)])
        elif not (isinstance(owner, ast.Name) and owner.id == "self"):
            return ""
        field, *path = reversed(names)
        if not path:
            return field
        return path[-1] if ".".join(path) in self._held.get(field, ()) else ""

    @staticmethod
    def _alias_reads(
        node: ast.ClassDef, held: dict[str, tuple[str, ...]]
    ) -> dict[int, str]:
        """Return, by id, each local read that stands for a field of ``held``."""
        methods = (m for m in node.body if isinstance(m, ast.FunctionDef))
        reads = {key: found for m in methods for key, found in aliases(m).items()}
        return {
            id(read): self_field(value)
            for value in ast.walk(node)
            if isinstance(value, ast.Attribute) and self_field(value) in held
            for read in reads.get(id(value), [])
        }
