"""Name the field of a class that one attribute access reads or writes."""

from __future__ import annotations

import ast
from typing import Self

from oo_ratchet.core.domain.instance_exprs import Receivers

from .local_names import aliases


class FieldNames:
    """The fields of one class, those packed in a bundle included.

    ``self.x`` is the field ``x``. So is ``self.F.x``, and ``b.x`` for a local
    ``b = self.F``, when ``F`` holds a bundle with the field ``x``: the name is
    the one the field would have on the class itself.
    """

    _instance: Receivers
    _held: dict[str, tuple[str, ...]]
    _copies: dict[int, str]

    def __new__(
        cls,
        node: ast.ClassDef,
        held: dict[str, tuple[str, ...]],
        instance: Receivers,
    ) -> Self:
        """Read the local aliases of the bundle fields ``held`` in ``node``."""
        self = super().__new__(cls)
        self._instance = instance
        self._held = held
        self._copies = cls._alias_reads(node, held, instance) if held else {}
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
        return [] if owner in self._instance else None

    @staticmethod
    def _alias_reads(
        node: ast.ClassDef, held: dict[str, tuple[str, ...]], instance: Receivers
    ) -> dict[int, str]:
        """Return, by id, each local read that stands for a field of ``held``."""
        kinds = (ast.FunctionDef, ast.AsyncFunctionDef)
        methods = (m for m in node.body if isinstance(m, kinds))
        copied = (aliases(m, instance).items() for m in methods)
        reads = {key: found for items in copied for key, found in items}
        return {
            id(read): instance.field(value)
            for value in ast.walk(node)
            if isinstance(value, ast.Attribute) and instance.field(value) in held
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
