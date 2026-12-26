"""Count a module's code lines: no blank lines, comments or docstrings."""

from __future__ import annotations

import ast
import io
import tokenize

type Span = tuple[tuple[int, int], tuple[int, int]]
type Definition = ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef


_NOT_CODE: frozenset[int] = frozenset(
    {
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENCODING,
        tokenize.ENDMARKER,
    }
)


def code_lines(source: str, tree: ast.Module) -> int:
    """Count the lines of ``source`` that carry code, for ``module_size``.

    Blank lines, comments and docstrings do not count.
    """
    return len(_code(source, tree))


def definition_code_lines(source: str, tree: ast.Module, node: Definition) -> int:
    """Count the code lines of ``node``, a class or function of ``tree``.

    Its decorators are included.
    """
    first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
    last = node.end_lineno or node.lineno
    return len(_code(source, tree) & set(range(first, last + 1)))


def _code(source: str, tree: ast.Module) -> set[int]:
    """Return the numbers of the lines of ``source`` that carry code."""
    lines = source_lines(source)
    nonblank = {n for n, line in enumerate(lines, 1) if line.strip()}
    return _token_lines("\n".join(lines), _docstrings(tree, lines)) & nonblank


def source_lines(source: str) -> list[str]:
    r"""Return the lines of ``source`` as the parser numbers them.

    The parser ends a line at ``\n``, ``\r\n`` and ``\r`` only.
    ``str.splitlines`` also ends one at a form feed and at six other
    characters, which a comment or a string may hold.
    """
    return source.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _docstrings(tree: ast.Module, lines: list[str]) -> list[Span]:
    spans: list[Span] = []
    for node in ast.walk(tree):
        if (
            not isinstance(
                node,
                ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
            )
            or not node.body
        ):
            continue
        first = node.body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            end_line = first.end_lineno or first.lineno
            start = (first.lineno, _chars(lines, first.lineno, first.col_offset))
            end = (end_line, _chars(lines, end_line, first.end_col_offset or 0))
            spans.append((start, end))
    return spans


def _token_lines(source: str, docstrings: list[Span]) -> set[int]:
    lines: set[int] = set()
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if _is_code(tok, docstrings):
            lines.update(range(tok.start[0], tok.end[0] + 1))
    return lines


def _is_code(tok: tokenize.TokenInfo, docstrings: list[Span]) -> bool:
    if tok.type in _NOT_CODE:
        return False
    return tok.type != tokenize.STRING or not _inside(tok, docstrings)


def _chars(lines: list[str], lineno: int, byte_col: int) -> int:
    """Convert an AST UTF-8 byte column to the tokenizer's character column."""
    line = lines[lineno - 1] if lineno <= len(lines) else ""
    return len(line.encode()[:byte_col].decode(errors="ignore"))


def _inside(tok: tokenize.TokenInfo, spans: list[Span]) -> bool:
    return any(start <= tok.start and tok.end <= end for start, end in spans)
