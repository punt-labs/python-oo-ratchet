"""Parse Python source; a tree Python cannot build is a syntax error."""

from __future__ import annotations

import ast
from collections.abc import Generator
from contextlib import contextmanager

__all__ = ["parse_expression", "parse_module"]

_UNBUILDABLE = "too deeply nested for Python to build its syntax tree"


def parse_module(text: str, filename: str = "<unknown>") -> ast.Module:
    """Return the tree of the module ``text``, read from ``filename``.

    Raises ``SyntaxError`` for a syntax error, and for source nested past what
    this interpreter builds: neither gives a tree to scan.
    """
    with _as_syntax_error(filename):
        return ast.parse(text, filename=filename)


def parse_expression(text: str) -> ast.Expression:
    """Return the tree of the expression ``text``; raise as ``parse_module`` does."""
    with _as_syntax_error("<annotation>"):
        return ast.parse(text, mode="eval")


@contextmanager
def _as_syntax_error(filename: str) -> Generator[None]:
    """Raise what the parser says of a source too deep for it as ``SyntaxError``."""
    try:
        yield
    except (RecursionError, MemoryError) as exc:
        if isinstance(exc, MemoryError) and not str(exc):
            raise  # the machine is out of memory, which says nothing of the source
        raise SyntaxError(_UNBUILDABLE, (filename, None, None, None)) from exc
