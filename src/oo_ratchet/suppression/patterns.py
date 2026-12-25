"""Detect and count lint/type suppression comments in one source file."""

from __future__ import annotations

import io
import math
import re
import token
import tokenize
from typing import Self

from oo_ratchet.core.domain.code_lines import source_lines

_NOQA_RE = re.compile(r"#\s*noqa\b")
_TYPE_IGNORE_RE = re.compile(r"#\s*type:\s*ignore\b")
_PYLINT_DISABLE_RE = re.compile(r"#\s*pylint:\s*disable\b")
_PYRIGHT_IGNORE_RE = re.compile(r"#\s*pyright:\s*ignore\b")
_FILE_LEVEL_RE = re.compile(
    r"#\s*(?:ruff:\s*noqa|flake8:\s*noqa|mypy:\s*ignore-errors|pyright:\s*basic"
    r"|pylint:\s*skip-file|pyright:\s*report\w+\s*=\s*false)\b"
)

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("noqa", _NOQA_RE),
    ("type_ignore", _TYPE_IGNORE_RE),
    ("pylint_disable", _PYLINT_DISABLE_RE),
    ("pyright_ignore", _PYRIGHT_IGNORE_RE),
    ("file_level", _FILE_LEVEL_RE),
)

PATTERN_NAMES: tuple[str, ...] = tuple(name for name, _ in PATTERNS)
_INLINE_PATTERNS = tuple(p for p in PATTERNS if p[0] != "file_level")

CATEGORIES: tuple[str, ...] = (*PATTERN_NAMES, "per_file_ignores")

# Token types that do not, on their own, make a line "code" for the purposes of
# counting suppressions. A line carrying only these tokens (e.g. just a comment,
# or just blank/indent/newline) cannot host a real suppression — it is
# annotation, not the code being annotated.
_NON_CODE_TOKEN_TYPES = frozenset(
    {
        token.NEWLINE,
        token.NL,
        token.INDENT,
        token.DEDENT,
        token.COMMENT,
        token.ENCODING,
        token.ENDMARKER,
    }
)


class FileSuppressions:
    """Count suppression comments on the code lines of one Python file."""

    _path: str
    _counts: dict[str, int]

    def __new__(cls, path: str, source: str) -> Self:
        """Count the suppressions in ``source``, labelled with ``path``."""
        self = super().__new__(cls)
        self._path = path
        self._counts = dict.fromkeys(PATTERN_NAMES, 0)
        self._scan(source)
        return self

    @property
    def path(self) -> str:
        """Return the scanned file's path."""
        return self._path

    @property
    def total(self) -> int:
        """Return the total suppression count for this file."""
        return sum(self._counts.values())

    def count(self, category: str) -> int:
        """Return the count for one suppression category."""
        return self._counts.get(category, 0)

    def to_dict(self) -> dict[str, int]:
        """Return the non-zero category counts."""
        return {k: v for k, v in self._counts.items() if v}

    def _scan(self, source: str) -> None:
        """Scan source for suppression comments on code lines.

        Uses the ``tokenize`` module so that ``# noqa`` text inside a string
        literal is not confused with a real comment token, and any line that
        holds a true ``COMMENT`` token alongside any non-trivial code token is
        counted regardless of whether the line also overlaps a multi-line
        string. This is the principled version of the regex-plus-AST heuristic
        it replaces, which had documented blind spots (``async def``,
        ``obj.attr =``, tuple targets, single-line docstrings containing the
        word ``noqa``).
        """
        try:
            # Tokenize the decoded text: re-encoding would clash with its cookie.
            tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
        except (tokenize.TokenError, SyntaxError, IndentationError):
            # Unparseable source must fail CLOSED, never degrade to zero: the
            # suppression ratchet compares this re-scanned worktree total against
            # the base-commit baseline (the base side is never re-tokenized), so
            # zeroing a file would push the total DOWN and the gate would read a
            # PR that both added suppressions and broke tokenization as "count
            # decreased -> PASS", hiding old and new suppressions. Degrade to an
            # OVER-count instead (every marker-bearing line, no code-line gate) so
            # the total can only rise or hold — matching scanner.py's fail-closed
            # contract and vox's original parse-failure direction.
            self._fallback_scan(source)
            return

        code_lines: set[int] = set()
        comments_by_line: dict[int, str] = {}
        for tok in tokens:
            if tok.type == token.COMMENT:
                comments_by_line[tok.start[0]] = tok.string
                continue
            if tok.type in _NON_CODE_TOKEN_TYPES:
                continue
            # STRING and every "real" code token (NAME, OP, NUMBER, etc.) mark
            # every line of the token's span as code. Module/function docstrings
            # are statement-position STRINGs and do carry code meaning — a noqa
            # marker outside the closing quote on the same line is a real
            # suppression for that statement.
            for line in range(tok.start[0], tok.end[0] + 1):
                code_lines.add(line)

        self._count_comments(comments_by_line, code_lines)

    def _count_comments(
        self, comments_by_line: dict[int, str], code_lines: set[int]
    ) -> None:
        """Count file-level directives anywhere, inline markers on code lines."""
        first_code: float = min(code_lines, default=math.inf)
        for lineno, comment_text in comments_by_line.items():
            on_code = lineno in code_lines
            if self._is_file_level(
                comment_text, before_code=lineno < first_code, own_line=not on_code
            ):
                self._counts["file_level"] += 1
            if on_code:
                self._tally(_INLINE_PATTERNS, comment_text)

    def _tally(
        self, patterns: tuple[tuple[str, re.Pattern[str]], ...], text: str
    ) -> None:
        """Count ``text`` once in each category whose marker it bears."""
        for name, pattern in patterns:
            if pattern.search(text):
                self._counts[name] += 1

    @staticmethod
    def _is_file_level(comment_text: str, *, before_code: bool, own_line: bool) -> bool:
        """Return whether a comment silences a tool for the whole file.

        A type-ignore marker does so above the first code line, and a pylint
        one on any line of its own.
        """
        if _FILE_LEVEL_RE.search(comment_text):
            return True
        if before_code and _TYPE_IGNORE_RE.search(comment_text):
            return True
        return own_line and _PYLINT_DISABLE_RE.search(comment_text) is not None

    def _fallback_scan(self, source: str) -> None:
        """Count every marker-bearing line when the source will not tokenize.

        No code-line gate is applied: a marker inside a string or comment is
        counted too. This over-counts by design so the total can only rise or
        hold on a tokenization failure, never fall — the fail-closed direction.
        """
        for line in source_lines(source):
            self._tally(PATTERNS, line)
