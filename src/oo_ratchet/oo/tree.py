"""Score a file or directory of modules: read the files, feed ``Scoring``."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.parsing import parse_module
from oo_ratchet.source_set import Source, SourceSelection

from .metrics import branchiest, module_metrics
from .scoring import Scoring


class Scorer(Scoring):
    """Score modules against OO quality thresholds.

    Keys are normalized repo-relative (POSIX) against ``repo_root`` so that
    scorer output, baseline keys, and git diff paths all intersect cleanly
    regardless of how the target path was spelled on the command line.
    """

    _branches: dict[str, str]

    def __new__(cls, target: Source, repo_root: Path | None = None) -> Self:
        """Score every file of ``target``.

        Paths are relative to ``repo_root`` (the current directory when None); a
        file outside it keeps its own path. A file with a syntax error yields an
        error row; an unreadable file raises.
        """
        root = repo_root if repo_root is not None else Path.cwd()
        branches: dict[str, str] = {}
        rows = [
            cls._score_or_error(p, root, branches)
            for p in SourceSelection(target).files()
        ]
        self = super().__new__(cls, rows)
        self._branches = branches
        return self

    def branches(self, file: str) -> str:
        """Return the functions of the scored ``file`` with the most branches.

        The text ends a sentence about the module: "" when no function is
        above 5. It was read from the tree the scores came from.
        """
        return self._branches[file]

    @staticmethod
    def _most(tree: ast.Module) -> str:
        named = ", ".join(
            f"`{name}` (line {line}) has {held}"
            for name, line, held in branchiest(tree)
        )
        return f"; the most branches: {named}" if named else ""

    @staticmethod
    def _normalize(path: Path, root: Path) -> str:
        resolved = path.resolve()
        try:
            return resolved.relative_to(root.resolve()).as_posix()
        except ValueError:
            return path.as_posix()

    @classmethod
    def _score_or_error(
        cls, path: Path, root: Path, branches: dict[str, str]
    ) -> dict[str, float | int | str]:
        """Score one module; a syntax error is a row, an unreadable file stops.

        A module too deeply nested to walk is such a row too.
        """
        key = cls._normalize(path, root)
        source = SourceSelection.read_source(path)
        try:
            tree = parse_module(source, key)
            branches[key] = cls._most(tree)
            return {"file": key, **module_metrics(source, tree)}
        except (SyntaxError, RecursionError) as exc:
            return {"file": key, "error": str(exc)}
