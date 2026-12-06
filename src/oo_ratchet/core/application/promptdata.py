"""Untrusted repository text, made safe to place in a model prompt."""

from __future__ import annotations

import json
from collections.abc import Mapping

_LINE_BREAKS = {0x85: "\\u0085", 0x2028: "\\u2028", 0x2029: "\\u2029"}


def clean(text: str) -> str:
    """Return ``text`` with each lone surrogate replaced by U+FFFD."""
    return "".join("�" if "\ud800" <= c <= "\udfff" else c for c in text)


def data_line(fields: Mapping[str, str]) -> str:
    """Return ``fields`` as one JSON object on one line: no string can end its line.

    JSON escapes the C0 line breaks; it leaves NEL, LINE SEPARATOR and PARAGRAPH
    SEPARATOR raw, and line-oriented readers split on them, so they are escaped too.
    """
    text = json.dumps({k: clean(v) for k, v in fields.items()}, ensure_ascii=False)
    return text.translate(_LINE_BREAKS)
