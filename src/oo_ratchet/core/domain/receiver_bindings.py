"""Syntactic binding counts, independent of ordering or control flow."""

from __future__ import annotations

import ast
from collections import Counter
from typing import Self

from .declaration import Declaration
from .function_shape import FunctionShape
from .scopes import bound_names, scope_children


class ReceiverBindings:
    """Count local bindings and declarations without entering nested bodies."""

    _owner: Declaration

    def __new__(cls, owner: Declaration) -> Self:
        """Wrap the function that ``owner`` declares."""
        self = super().__new__(cls)
        self._owner = owner
        return self

    def counts(self) -> Counter[str]:
        """Count parameters, writes, captures, declarations and deletions alike."""
        writes = Counter(a.arg for a in FunctionShape(self._owner).parameters())
        for node in self._nodes():
            writes.update(bound_names(node))
        return writes

    def _nodes(self) -> list[ast.AST]:
        pending: list[ast.AST] = list(reversed(self._owner.node.body))
        out: list[ast.AST] = []
        while pending:
            node = pending.pop()
            out.append(node)
            pending.extend(reversed(scope_children(node)))
        return out
