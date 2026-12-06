"""The gate behind ``make check-comments``.

It reads the comments and docstrings of every ``.py`` file under the given
paths and fails on a tracker reference: a Linear key, a tracker URL, or an
issue or pull request number. Comments come from the tokenizer and docstrings
from the syntax tree, so a string literal that is neither is never read and
code is never read at all.

Exit status: 0 clean, 1 a tracker reference, 2 a file that cannot be read or
parsed. ``--narration`` also lists editing-history phrases as advisory lines;
they never change the exit status, because the same words can describe current
behavior.
"""

from __future__ import annotations

import argparse
import ast
import io
import re
import sys
import tokenize
from dataclasses import dataclass
from pathlib import Path

_REPOS = "lux|vox|quarry|z-spec|biff|punt-kit|beadle|ethos|oo-ratchet"
_TRACKER = re.compile(
    "|".join(
        [
            r"\bPL-\d+\b",
            r"\blinear\.app/\S*",
            r"\bgithub\.com/[\w.-]+/[\w.-]+/(?:issues|pull)/\d+",
            r"\b(?:PR|pull request|issue) #\d+",
            rf"\b(?:{_REPOS})(?: PR)? #\d+",
        ]
    ),
    re.IGNORECASE,
)
_PHRASES = (
    "now uses",
    "used to do",
    "used to be",
    "no longer",
    "previously",
    "formerly",
    "was changed",
    "was renamed",
    "was moved",
)
_NARRATION = re.compile(
    r"\b(?:" + "|".join(re.escape(p) for p in _PHRASES) + r")\b", re.IGNORECASE
)
_DEFS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


@dataclass(frozen=True)
class Finding:
    """One match of a pattern in a comment or docstring line."""

    path: Path
    line: int
    kind: str
    text: str

    def render(self) -> str:
        """Return the ``path:line: message`` form."""
        return f"{self.path}:{self.line}: {self.kind}: {self.text!r}"


class UnreadableError(Exception):
    """A file the gate cannot read, tokenize or parse."""


def _docstring_lines(tree: ast.Module) -> list[tuple[int, str]]:
    """Return ``(line number, line)`` for every docstring of the tree."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, _DEFS) or not node.body:
            continue
        first = node.body[0]
        if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)):
            continue
        value = first.value.value
        if isinstance(value, str):
            for offset, text in enumerate(value.split("\n")):
                found.append((first.lineno + offset, text))
    return found


def _comment_lines(source: str) -> list[tuple[int, str]]:
    """Return ``(line number, comment)`` for every comment token."""
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return [(t.start[0], t.string) for t in tokens if t.type == tokenize.COMMENT]


def scan_file(path: Path) -> list[tuple[Finding, bool]]:
    """Return each finding of ``path`` with whether it is a tracker reference.

    Raises:
        UnreadableError: The file cannot be decoded, tokenized or parsed.
    """
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        lines = _comment_lines(source) + _docstring_lines(tree)
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as error:
        raise UnreadableError(f"{path}: {type(error).__name__}: {error}") from error
    except tokenize.TokenError as error:
        raise UnreadableError(f"{path}: TokenError: {error}") from error
    out: dict[tuple[int, str, str], tuple[Finding, bool]] = {}
    for number, text in lines:
        for match in _TRACKER.finditer(text):
            finding = Finding(path, number, "tracker reference", match.group(0))
            out[(number, finding.kind, finding.text)] = (finding, True)
        for match in _NARRATION.finditer(text):
            finding = Finding(path, number, "narration (advisory)", match.group(0))
            out[(number, finding.kind, finding.text)] = (finding, False)
    return sorted(out.values(), key=lambda pair: (pair[0].line, pair[0].text))


def _files(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    if root.is_dir():
        return sorted(root.rglob("*.py"))
    raise UnreadableError(f"{root}: no such file or directory")


def main(argv: list[str] | None = None) -> int:
    """Scan the paths and return the exit status."""
    parser = argparse.ArgumentParser(prog="comment_gate")
    parser.add_argument("paths", nargs="*", default=["src"], type=Path)
    parser.add_argument("--narration", action="store_true")
    args = parser.parse_args(argv)
    trackers = 0
    broken = 0
    for root in args.paths:
        try:
            files = _files(root)
        except UnreadableError as error:
            sys.stderr.write(f"{error}\n")
            broken += 1
            continue
        for path in files:
            try:
                results = scan_file(path)
            except UnreadableError as error:
                sys.stderr.write(f"{error}\n")
                broken += 1
                continue
            for finding, is_tracker in results:
                trackers += is_tracker
                if is_tracker or args.narration:
                    sys.stdout.write(finding.render() + "\n")
    if broken:
        return 2
    return 1 if trackers else 0


if __name__ == "__main__":
    sys.exit(main())
