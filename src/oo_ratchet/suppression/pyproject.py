"""Count ``[tool.ruff.lint.per-file-ignores]`` rule codes in pyproject.toml."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Self

from oo_ratchet.core.adapters.presence import Presence
from oo_ratchet.core.domain.parsed import is_list, is_table


class PyprojectError(Exception):
    """An existing ``pyproject.toml`` could not be read or parsed.

    Raised only when the file EXISTS but is unreadable or invalid TOML, so the
    per-file-ignores count is never silently zeroed -- that would undercount the
    suppression total and let a real increase pass. A missing file, or one
    without a per-file-ignores section, legitimately contributes 0 and does not
    raise. The CLI catches this as a controlled non-zero.
    """


class PerFileIgnoresCounter:
    """Count the rule codes waived under ruff's per-file-ignores table."""

    _codes: dict[str, tuple[str, ...]]

    def __new__(cls, pyproject_path: Path) -> Self:
        """Count the per-file-ignore rule codes in ``pyproject_path``."""
        self = super().__new__(cls)
        self._codes = {}
        self._parse(pyproject_path)
        return self

    @property
    def total(self) -> int:
        """Return the total number of per-file-ignore rule codes."""
        return sum(len(codes) for codes in self._codes.values())

    @property
    def breakdown(self) -> dict[str, int]:
        """Return the code count per glob pattern."""
        return {pattern: len(codes) for pattern, codes in self._codes.items()}

    @property
    def codes(self) -> dict[str, tuple[str, ...]]:
        """Return the rule codes ignored under each glob pattern."""
        return dict(self._codes)

    def _parse(self, pyproject_path: Path) -> None:
        try:
            if not Presence(pyproject_path).exists():
                return  # no pyproject.toml legitimately contributes 0
            text = pyproject_path.read_text()
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"cannot read {pyproject_path}: {exc}"
            raise PyprojectError(msg) from exc
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            msg = f"invalid TOML in {pyproject_path}: {exc}"
            raise PyprojectError(msg) from exc
        self._count_ignores(data, pyproject_path)

    def _count_ignores(self, data: dict[str, object], path: Path) -> None:
        # Navigate defensively: a non-table ancestor (e.g. `tool = "x"`) means
        # there is no per-file-ignores section to count -> 0. But a section that
        # EXISTS with the wrong shape (not a table, or a non-list code list) is
        # corrupt data that would undercount -> fail closed.
        tool = data.get("tool")
        ruff = tool.get("ruff") if is_table(tool) else None
        lint = ruff.get("lint") if is_table(ruff) else None
        if not is_table(lint) or "per-file-ignores" not in lint:
            return  # section genuinely absent -> legitimately 0
        ignores = lint["per-file-ignores"]
        if not is_table(ignores):
            msg = f"[tool.ruff.lint.per-file-ignores] in {path} is not a table"
            raise PyprojectError(msg)
        for pattern, codes in ignores.items():
            if not is_list(codes):
                msg = f"per-file-ignores[{pattern!r}] in {path} is not a list"
                raise PyprojectError(msg)
            self._codes[pattern] = tuple(map(str, codes))
