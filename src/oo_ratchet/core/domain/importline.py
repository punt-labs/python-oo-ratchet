"""The one ``@``-import line a tool keeps in a repository's ``CLAUDE.md``."""

from __future__ import annotations

from typing import Self


class ImportLine:
    """Add one import line to a host file's bytes, leaving every other byte."""

    _line: bytes

    def __new__(cls, line: str) -> Self:
        """Own ``line``, written without a line end."""
        self = super().__new__(cls)
        self._line = line.encode("utf-8")
        return self

    def added(self, host: bytes) -> bytes:
        """Return ``host`` with the line at its end; unchanged when present."""
        lines = host.splitlines(keepends=True)
        if any(line.rstrip(b"\r\n") == self._line for line in lines):
            return host
        separator = b"\n" if lines and not host.endswith((b"\n", b"\r")) else b""
        return host + separator + self._line + b"\n"
