"""Count the per-file-ignore rule codes of one ruff config file."""

from __future__ import annotations

import codecs
import os
import re
import tomllib
from pathlib import Path, PurePosixPath
from typing import Self

from oo_ratchet.core.domain.parsed import is_list, is_table


class PyprojectError(Exception):
    """An existing ruff config file could not be read or parsed.

    Raised only when the file EXISTS but is unreadable or invalid TOML, so the
    per-file-ignores count is never silently zeroed -- that would undercount the
    suppression total and let a real increase pass. A missing file, or one
    without a per-file-ignores section, legitimately contributes 0 and does not
    raise. The CLI catches this as a controlled non-zero.
    """


class UnparseableError(PyprojectError):
    """A config file is not UTF-8 TOML, so ruff cannot honour it either."""


# ``$NAME``, ``${NAME}`` and ``${NAME:-default}``, as ruff reads them.
_VARIABLE = re.compile(
    r"\$(?:\{([A-Za-z_]\w*)(?::-([^}]*))?\}|([A-Za-z_]\w*))", re.ASCII
)


def expanded(written: str) -> str | None:
    """Return the path ruff reads for ``extend = written``.

    A variable takes its value, even an empty one; an unset one takes its
    default as written. A leading ``~`` is the home directory. ``None`` when a
    ``$`` is left: ruff fails on it, or it is a form not expanded here.
    """

    def value(found: re.Match[str]) -> str:
        unset = found[0] if found[2] is None else found[2]
        return os.environ.get(found[1] or found[3], unset)

    text = _VARIABLE.sub(value, written)
    if "$" in text:
        return None
    if written == "~" or written.startswith("~/"):
        return str(Path.home()) + text[1:]
    return text


class PerFileIgnoresCounter:
    """Count the rule codes one ruff config file waives per file pattern.

    Ruff's settings are under ``[tool.ruff]`` in a file named
    ``pyproject.toml`` and are the whole file under any other name. Among them,
    ``per-file-ignores`` and ``extend-per-file-ignores`` count, under ``lint``
    or above it.
    """

    _codes: dict[str, tuple[str, ...]]
    _extends: str | None

    def __new__(cls, data: bytes, name: str, label: str) -> Self:
        """Count the per-file-ignore rule codes of the config ``data``.

        ``name`` says which form it is in; ``label`` names it in an error.
        """
        self = super().__new__(cls)
        self._codes = {}
        self._extends = None
        self._parse(data, name, label)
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

    def _parse(self, data: bytes, name: str, label: str) -> None:
        try:
            parsed = tomllib.loads(data.removeprefix(codecs.BOM_UTF8).decode())
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            msg = f"invalid TOML in {label}: {exc}"
            raise UnparseableError(msg) from exc
        if PurePosixPath(name).name == "pyproject.toml":
            self._read_ruff(self._tool_ruff(parsed), "tool.ruff.", label)
        else:
            self._read_ruff(parsed, "", label)

    @staticmethod
    def _tool_ruff(data: dict[str, object]) -> dict[str, object]:
        # Navigate defensively: a non-table ancestor (e.g. `tool = "x"`) means
        # there is no ruff section to count -> 0.
        tool = data.get("tool")
        ruff = tool.get("ruff") if is_table(tool) else None
        return ruff if is_table(ruff) else {}

    def _read_ruff(self, ruff: dict[str, object], prefix: str, label: str) -> None:
        self._read_extends(ruff, label)
        self._count_ignores(ruff, prefix, label)
        self._count_ignores(ruff.get("lint"), f"{prefix}lint.", label)

    def _read_extends(self, ruff: dict[str, object], label: str) -> None:
        if "extend" not in ruff:
            return
        extends = ruff["extend"]
        if not isinstance(extends, str):
            msg = f"ruff's extend in {label} is not a string"
            raise PyprojectError(msg)
        self._extends = extends

    def _count_ignores(self, section: object, prefix: str, label: str) -> None:
        if not is_table(section):
            return  # section genuinely absent -> legitimately 0
        for key in ("per-file-ignores", "extend-per-file-ignores"):
            if key in section:
                self._count_table(section[key], f"{prefix}{key}", label)

    def _count_table(self, ignores: object, name: str, label: str) -> None:
        # A section that EXISTS with the wrong shape (not a table, or a non-list
        # code list) is corrupt data that would undercount -> fail closed.
        if not is_table(ignores):
            msg = f"ruff's [{name}] in {label} is not a table"
            raise PyprojectError(msg)
        for pattern, codes in ignores.items():
            if not is_list(codes):
                msg = f"ruff's {name}[{pattern!r}] in {label} is not a list"
                raise PyprojectError(msg)
            found = tuple(map(str, codes))
            self._codes[pattern] = self._codes.get(pattern, ()) + found
