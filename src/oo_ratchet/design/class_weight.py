"""How much of a class is wrapping, and how much is work."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from .class_work import ClassWork

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["ClassWeight"]

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _statements(nodes: Sequence[ast.stmt]) -> int:
    """Count the statements in ``nodes``, docstrings aside."""
    every = [n for node in nodes for n in ast.walk(node) if isinstance(n, ast.stmt)]
    text = [n for n in every if isinstance(n, ast.Expr)]
    return len(every) - sum(isinstance(n.value, ast.Constant) for n in text)


@dataclass(frozen=True, slots=True)
class ClassWeight:
    """The statements of a class: what makes it a class, and what it does."""

    wrapper: int
    """The class line, its fields and its constructors."""
    work: int
    """The bodies of its other methods."""

    @classmethod
    def of(cls, node: ast.ClassDef) -> Self:
        """Weigh the class ``node``."""
        defs = [n for n in node.body if isinstance(n, _FUNCTIONS)]
        methods = [n for n in defs if n.name not in ClassWork.BUILDERS]
        work = _statements(methods) - len(methods)
        return cls(_statements([node]) - work - len(methods), work)

    @property
    def wrapper_share(self) -> float:
        """Return the share of the class that is wrapper: near 1 for a tiny class."""
        return round(self.wrapper / (self.wrapper + self.work), 3)
