"""Read a gate's ``[tool.oo-ratchet.*]`` table from pyproject.toml."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.parsed import is_table

from .presence import Presence

if TYPE_CHECKING:
    from pathlib import Path


def pyproject_table(path: Path, *keys: str) -> dict[str, object]:
    """Return the table at ``keys`` in the pyproject.toml at ``path``.

    A missing file is an empty config, and a table that is genuinely absent
    is ``{}``. A key that exists with the wrong shape is corrupt data that
    would undercount, so it raises instead.

    Raises:
        StateError: the file cannot be read or parsed, or a key exists with
            the wrong shape.
    """
    node: object = _load(path)
    for key in keys:
        if not is_table(node) or key not in node:
            return {}
        node = node[key]
    if not is_table(node):
        raise StateError(f"[{'.'.join(keys)}] in {path} is not a table")
    return node


def _load(path: Path) -> dict[str, object]:
    try:
        if not Presence(path).exists():
            return {}  # no pyproject.toml legitimately configures nothing
        return tomllib.loads(path.read_text())
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise StateError(f"cannot read {path}: {exc}") from exc
