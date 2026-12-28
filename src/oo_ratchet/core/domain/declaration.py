"""A syntactic owner of advisory data-design findings."""

from __future__ import annotations

import ast
from dataclasses import dataclass

from .astnames import receiver_of
from .findings import Finding, Rules
from .modules import Module


@dataclass(frozen=True, slots=True)
class Declaration:
    """Identify a class or function without line numbers in its symbol key."""

    module: Module
    node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
    symbol: str
    kind: str
    eligible: bool = True
    """False in a module the data rules skip: the entry and adapter layers."""

    @property
    def code(self) -> ast.AST:
        """Return the code: a whole module stands in a class node.

        Python reads some statements in a module that it refuses in a class.
        """
        whole = self.kind == "module"
        return ast.Module(self.node.body, []) if whole else self.node

    def finding(self, rule: Rules, detail: str) -> Finding:
        """Attach a rule result to this declaration."""
        return self.module.finding(
            rule, Finding.Site(self.node.lineno, self.symbol), detail
        )

    @property
    def key(self) -> tuple[str, str]:
        """Return the module key and dotted symbol that name this declaration."""
        return self.module.key, self.symbol

    @property
    def receiver(self) -> ast.arg | None:
        """Return the ``self``/``cls`` parameter of a non-static method, else None."""
        if self.kind != "method" or isinstance(self.node, ast.ClassDef):
            return None
        return receiver_of(self.node)
