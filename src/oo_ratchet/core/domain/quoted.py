"""Read the expression a string holds, as a quoted annotation does."""

from __future__ import annotations

import ast
import warnings

__all__ = ["expression_in"]

_LONGEST = 500


def expression_in(text: str) -> ast.expr | None:
    """Return the expression ``text`` is, when it reads as one.

    A quoted annotation does. Most strings do not. One that only looks like
    code can make the parser warn, and one over ``_LONGEST`` can be nested
    too deep to read.
    """
    if len(text) > _LONGEST:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError):
        return None
