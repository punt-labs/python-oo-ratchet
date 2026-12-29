"""Count the per-file-ignore rule codes of one ruff config file."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Self

from oo_ratchet.core.adapters.presence import Presence
from oo_ratchet.core.domain.parsed import is_list, is_table


class PyprojectError(Exception):
    """An existing ruff config file could not be read or parsed.

    Raised only when the file EXISTS but is unreadable or invalid TOML, so the
    per-file-ignores count is never silently zeroed -- that would undercount the
    suppression total and let a real increase pass. A missing file, or one
    without a per-file-ignores section, legitimately contributes 0 and does not
    raise. The CLI catches this as a controlled non-zero.
    """


class PerFileIgnoresCounter:
    """Count the rule codes one ruff config file waives per file pattern.

    A file named ``pyproject.toml`` holds them under ``[tool.ruff.lint]``; any
    other name is in ``ruff.toml`` form, under ``[lint]`` or the top level.
    Both ``per-file-ignores`` and ``extend-per-file-ignores`` count.
    """

    _codes: dict[str, tuple[str, ...]]
    _extends: str | None

    def __new__(cls, config_path: Path) -> Self:
        """Count the per-file-ignore rule codes in ``config_path``."""
        self = super().__new__(cls)
        self._codes = {}
        self._extends = None
        self._parse(config_path)
        return self

    @property
    def total(self) -> int:
        """Return the total number of per-file-ignore rule codes."""
        return sum(len(codes) for codes in self._codes.values())

    @property
    def codes(self) -> dict[str, tuple[str, ...]]:
        """Return the rule codes ignored under each glob pattern."""
        return dict(self._codes)

    @property
    def extends(self) -> str | None:
        """Return the file this config names in ``extend``, as written."""
        return self._extends

    def _parse(self, path: Path) -> None:
        try:
            if not Presence(path).exists():
                return  # no config file legitimately contributes 0
            text = path.read_text()
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"cannot read {path}: {exc}"
            raise PyprojectError(msg) from exc
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            msg = f"invalid TOML in {path}: {exc}"
            raise PyprojectError(msg) from exc
        if path.name == "pyproject.toml":
            self._read_pyproject(data, path)
        else:
            self._read_ruff(data, path)

    def _read_pyproject(self, data: dict[str, object], path: Path) -> None:
        # Navigate defensively: a non-table ancestor (e.g. `tool = "x"`) means
        # there is no ruff section to count -> 0.
        tool = data.get("tool")
        ruff = tool.get("ruff") if is_table(tool) else None
        if not is_table(ruff):
            return
        self._read_extends(ruff, path)
        self._count_ignores(ruff.get("lint"), "tool.ruff.lint.", path)

    def _read_ruff(self, data: dict[str, object], path: Path) -> None:
        self._read_extends(data, path)
        self._count_ignores(data, "", path)
        self._count_ignores(data.get("lint"), "lint.", path)

    def _read_extends(self, ruff: dict[str, object], path: Path) -> None:
        if "extend" not in ruff:
            return
        extends = ruff["extend"]
        if not isinstance(extends, str):
            msg = f"ruff's extend in {path} is not a string"
            raise PyprojectError(msg)
        self._extends = extends

    def _count_ignores(self, section: object, prefix: str, path: Path) -> None:
        if not is_table(section):
            return  # section genuinely absent -> legitimately 0
        for key in ("per-file-ignores", "extend-per-file-ignores"):
            if key in section:
                self._count_table(section[key], f"{prefix}{key}", path)

    def _count_table(self, ignores: object, name: str, path: Path) -> None:
        # A section that EXISTS with the wrong shape (not a table, or a non-list
        # code list) is corrupt data that would undercount -> fail closed.
        if not is_table(ignores):
            msg = f"ruff's [{name}] in {path} is not a table"
            raise PyprojectError(msg)
        for pattern, codes in ignores.items():
            if not is_list(codes):
                msg = f"ruff's {name}[{pattern!r}] in {path} is not a list"
                raise PyprojectError(msg)
            found = tuple(map(str, codes))
            self._codes[pattern] = self._codes.get(pattern, ()) + found
