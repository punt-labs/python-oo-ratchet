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
        owner, attributes = _spelled(node)
        prefix = self._prefix(owner)
        if prefix is None:
            return ""
        field, *path = [*prefix, *attributes]
        if not path:
            return field
        return path[-1] if ".".join(path) in self._held.get(field, ()) else ""

    def _prefix(self, owner: ast.expr) -> list[str] | None:
        """Return the names ``owner`` stands for before what is read off it.

        ``self`` stands for none and an alias of a field for that field. Any
        other owner is not the instance: ``None``.
        """
        if id(owner) in self._copies:
            return [self._copies[id(owner)]]
        is_self = isinstance(owner, ast.Name) and owner.id == "self"
        return [] if is_self else None

    @staticmethod
    def _alias_reads(
        node: ast.ClassDef, held: dict[str, tuple[str, ...]]
    ) -> dict[int, str]:
        """Return, by id, each local read that stands for a field of ``held``."""
        kinds = (ast.FunctionDef, ast.AsyncFunctionDef)
        methods = (m for m in node.body if isinstance(m, kinds))
        reads = {key: found for m in methods for key, found in aliases(m).items()}
        return {
            id(read): self_field(value)
            for value in ast.walk(node)
            if isinstance(value, ast.Attribute) and self_field(value) in held
            for read in reads.get(id(value), [])
        }


def _spelled(node: ast.Attribute) -> tuple[ast.expr, list[str]]:
    """Return the owner an attribute chain starts at, and the names read off it."""
    names: list[str] = []
    owner: ast.expr = node
    while isinstance(owner, ast.Attribute):
        names.insert(0, owner.attr)
        owner = owner.value
    return owner, names
