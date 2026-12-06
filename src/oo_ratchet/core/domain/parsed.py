"""Typed views of parsed TOML and JSON values.

A parsed document is ``object``. These readers narrow one value to a typed
container, or say it is not one, so callers never hold an unknown type.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypeIs


def is_table(value: object) -> TypeIs[dict[str, object]]:
    """Return whether ``value`` is a table.

    TOML and JSON tables have string keys by construction, so the keys are not
    checked again.
    """
    return isinstance(value, dict)


def is_mapping(value: object) -> TypeIs[Mapping[object, object]]:
    """Return whether ``value`` is a mapping."""
    return isinstance(value, Mapping)


def is_sequence(value: object) -> TypeIs[list[object] | tuple[object, ...]]:
    """Return whether ``value`` is a list or a tuple."""
    return isinstance(value, (list, tuple))


def is_list(value: object) -> TypeIs[list[object]]:
    """Return whether ``value`` is a list."""
    return isinstance(value, list)


def as_strings(value: object) -> list[str] | None:
    """Return ``value`` as a list of strings, else ``None``."""
    if not is_list(value):
        return None
    found = [item for item in value if isinstance(item, str)]
    return found if len(found) == len(value) else None
