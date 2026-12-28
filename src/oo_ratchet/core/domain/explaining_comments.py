"""Shortlist the comments that may explain what a named function would (Comments)."""

from __future__ import annotations

import ast
import io
import tokenize
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import takewhile

from .modules import Module, ModuleIndex
from .smell_candidate import Candidate, Smell, excerpt_of

MOST_COMMENTS = 10
"""The most comments one request asks about: about 15 KB of excerpts at most."""
_LONG_COMMENT = 3
_LONG_CODE = 5
# Instructions to a tool, not words for a reader.
_DIRECTIVES = ("noqa", "type:", "pragma", "pylint", "pyright", "nosec", "fmt:")


@dataclass(frozen=True, slots=True)
class _Block:
    """Consecutive full-line comments at one column, first and last line."""

    first: int
    last: int
    column: int

    @property
    def length(self) -> int:
        """Return how many lines the comment holds."""
        return self.last - self.first + 1

    def code_after(self, lines: Sequence[str]) -> int:
        """Return how many lines of code follow before a blank, comment or dedent."""

        def belongs(line: str) -> bool:
            code = line.strip()
            indented = len(line) - len(line.lstrip()) >= self.column
            return bool(code) and indented and not code.startswith("#")

        return sum(1 for _ in takewhile(belongs, lines[self.last :]))


def explaining_comments(index: ModuleIndex) -> tuple[Candidate, ...]:
    """Return at most ``MOST_COMMENTS`` comments to judge, largest first.

    A comment inside a function counts when it is three or more lines long, or
    when five or more lines of code follow it. Size is the two together.
    """
    found = [c for module in index.modules() for c in _candidates(module)]
    found.sort(key=lambda pair: -pair[0])
    return tuple(candidate for _, candidate in found[:MOST_COMMENTS])


def _candidates(module: Module) -> Iterator[tuple[int, Candidate]]:
    lines = module.text.splitlines()
    functions = list(_functions(module.tree, ""))
    for block in _blocks(module.text):
        code = block.code_after(lines)
        if block.length < _LONG_COMMENT and code < _LONG_CODE:
            continue
        holding = [
            (node.lineno, name)
            for name, node in functions
            if node.lineno < block.first <= (node.end_lineno or node.lineno)
        ]
        if not holding:
            continue
        symbol = max(holding)[1]
        hint = f"a {block.length}-line comment before {code} lines of code"
        text = excerpt_of(lines, block.first, block.last + code, block.first)
        candidate = Candidate(
            Smell.COMMENTS, module.path, block.first, symbol, hint, text
        )
        yield block.length + code, candidate


def _blocks(text: str) -> Iterator[_Block]:
    """Yield the full-line comment blocks of ``text``, directives left out."""
    block: _Block | None = None
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        line, column = token.start
        if token.type != tokenize.COMMENT or token.line[:column].strip():
            continue
        words = token.string.lstrip("#").strip()
        if words.startswith(_DIRECTIVES):
            continue
        if block and line == block.last + 1 and column == block.column:
            block = _Block(block.first, line, column)
            continue
        if block:
            yield block
        block = _Block(line, line, column)
    if block:
        yield block


def _functions(
    node: ast.AST, prefix: str
) -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Yield every function under ``node`` with its dotted name."""
    for child in ast.iter_child_nodes(node):
        name = prefix
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = f"{prefix}.{child.name}" if prefix else child.name
            if not isinstance(child, ast.ClassDef):
                yield name, child
        yield from _functions(child, name)
