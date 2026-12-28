"""Shortlist the comments that may explain what a named function would (Comments)."""

from __future__ import annotations

import ast
import io
import tokenize
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from itertools import groupby, islice, takewhile

from .modules import Module
from .smell_candidate import Candidate, Skip, Smell, Span, skip_none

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


@dataclass(frozen=True, slots=True)
class _Commented:
    """One module's lines and functions, to place its comments in."""

    module: Module
    lines: tuple[str, ...]
    functions: tuple[tuple[str, Span], ...]

    def candidates(self) -> Iterator[tuple[int, Candidate]]:
        """Yield each comment to judge with its size."""
        for block in _blocks(self.module.text):
            code = block.code_after(self.lines)
            symbol = self._owner(block.first)
            if symbol and (block.length >= _LONG_COMMENT or code >= _LONG_CODE):
                span = Span(block.first, block.last + code)
                yield (
                    block.length + code,
                    Candidate(
                        Smell.COMMENTS,
                        self.module.path,
                        block.first,
                        symbol,
                        f"a {block.length}-line comment before {code} lines of code",
                        span.excerpt(self.lines),
                    ),
                )

    def _owner(self, line: int) -> str:
        """Return the innermost function whose body holds ``line``, else ``""``."""
        holding = [
            (span.first, name)
            for name, span in self.functions
            if span.first < line <= span.last
        ]
        return max(holding, default=(0, ""))[1]


def explaining_comments(
    modules: Iterable[Module], skip: Skip = skip_none
) -> tuple[Candidate, ...]:
    """Return at most ``MOST_COMMENTS`` comments to judge, largest first.

    A comment inside a function counts when it is three or more lines long, or
    when five or more lines of code follow it. Size is the two together. A
    comment ``skip`` accepts is left out before the cap.
    """
    found = [
        sized
        for module in modules
        for sized in _Commented(
            module,
            tuple(module.text.splitlines()),
            tuple(_functions(module.tree, "")),
        ).candidates()
    ]
    found.sort(key=lambda sized: -sized[0])
    wanted = (candidate for _, candidate in found if not skip(candidate))
    return tuple(islice(wanted, MOST_COMMENTS))


def _comment_lines(text: str) -> Iterator[tuple[int, int]]:
    """Yield the line and column of each full-line comment, directives left out."""
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        line, column = token.start
        alone = token.type == tokenize.COMMENT and not token.line[:column].strip()
        if alone and not token.string.lstrip("# ").startswith(_DIRECTIVES):
            yield line, column


def _blocks(text: str) -> Iterator[_Block]:
    """Yield the comments of ``text`` as blocks of adjacent lines at one column."""
    numbered = enumerate(_comment_lines(text))
    # Adjacent lines keep the same difference between line and position.
    for (_, column), run in groupby(numbered, lambda n: (n[1][0] - n[0], n[1][1])):
        lines = [line for _, (line, _) in run]
        yield _Block(lines[0], lines[-1], column)


def _functions(node: ast.AST, prefix: str) -> Iterator[tuple[str, Span]]:
    """Yield every function under ``node`` with its dotted name and lines."""
    for child in ast.iter_child_nodes(node):
        name = prefix
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = f"{prefix}.{child.name}" if prefix else child.name
            if not isinstance(child, ast.ClassDef):
                yield name, Span(child.lineno, child.end_lineno or child.lineno)
        yield from _functions(child, name)
