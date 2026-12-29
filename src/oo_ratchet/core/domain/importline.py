"""The one ``@``-import line a tool keeps in a repository's ``CLAUDE.md``.

Claude Code follows an ``@``-import only at the top level of the file, so a line
inside a fenced or indented code block is text, neither found nor removed.
"""

from __future__ import annotations

import re
from typing import Self

_TOOL_IMPORT = re.compile(rb"@\.punt-labs/(?:local/)?[^/\s]+/CLAUDE\.md")
"""A line some tool owns; new lines are placed among these in code-point order."""
_OPENER = re.compile(
    rb" {0,3}((?:[-+*]|[0-9]{1,9}[.)]) {1,4})?(`{3,}(?=[^`]*$)|~{3,}).*"
)
"""A fence opener, perhaps after a list marker; a backtick fence's info string
holds no backtick, so a line starting with an inline code span opens nothing."""
_CLOSER = re.compile(rb"( *)(`{3,}|~{3,})[ \t]*")
_ENDS = (b"\n", b"\r")


class ImportLineError(ValueError):
    """The host file cannot take the change asked of it; the message says why."""


class _Fence:
    """The code fence a reader of a Markdown file is inside, if any."""

    _marker: bytes
    _indent: int
    """How far the list marker before the opener moves its closer in."""

    def __new__(cls) -> Self:
        """Start outside any fence."""
        self = super().__new__(cls)
        self._marker = b""
        self._indent = 0
        return self

    @property
    def open(self) -> bool:
        """Return whether a fence is open after the lines read so far."""
        return bool(self._marker)

    def top_level(self, bare: bytes) -> bool:
        """Read one line without its end; return whether it is outside all code."""
        if not self._marker:
            self._open(bare)
            return not bare.startswith((b"    ", b"\t"))
        closer = _CLOSER.fullmatch(bare)
        if (
            closer
            and len(closer[1]) <= self._indent + 3
            and closer[2].startswith(self._marker)
        ):
            self._marker = b""
        return False

    def _open(self, bare: bytes) -> None:
        """Enter the fence ``bare`` opens, if it opens one."""
        opener = _OPENER.fullmatch(bare)
        if opener:
            self._marker = opener[2]
            self._indent = len(opener[1] or b"")


class _Host:
    """A host file's physical lines, each marked top-level or inside a code block."""

    _lines: list[bytes]
    _top: list[bool]
    _fence: _Fence

    def __new__(cls, text: bytes) -> Self:
        """Split ``text`` on its line ends, which the lines keep."""
        self = super().__new__(cls)
        self._lines = text.splitlines(keepends=True)
        self._fence = _Fence()
        self._top = [
            self._fence.top_level(line.rstrip(b"\r\n")) for line in self._lines
        ]
        return self

    def tops(self) -> list[tuple[int, bytes]]:
        """Return each top-level line's index and text without its end."""
        return [
            (index, line.rstrip(b"\r\n"))
            for index, (line, top) in enumerate(
                zip(self._lines, self._top, strict=True)
            )
            if top
        ]

    def inserted(self, line: bytes) -> bytes:
        """Return the text with ``line`` in its sorted place among tool imports.

        Raises:
            ImportLineError: a code fence is still open at the end.
        """
        if self._fence.open:
            msg = "ends inside an unclosed code fence; close it first"
            raise ImportLineError(msg)
        after = self._place(line)
        eol = self._eol()
        lines = list(self._lines)
        unended = after and not lines[after - 1].endswith(_ENDS)
        lines.insert(after, (eol if unended else b"") + line + eol)
        return b"".join(lines)

    def _place(self, line: bytes) -> int:
        """Return the index ``line`` goes before: sorted among the tool imports."""
        ours = [(i, bare) for i, bare in self.tops() if _TOOL_IMPORT.fullmatch(bare)]
        if not ours:
            return len(self._lines)
        return next((i for i, bare in ours if bare > line), ours[-1][0] + 1)

    def without(self, indexes: set[int]) -> bytes:
        """Return the text without the lines at ``indexes``."""
        return b"".join(
            line for index, line in enumerate(self._lines) if index not in indexes
        )

    def _eol(self) -> bytes:
        """Return the file's first line end, or a newline when it has none."""
        for line in self._lines:
            if line.endswith(_ENDS):
                return line[len(line.rstrip(b"\r\n")) :]
        return b"\n"


class ImportLine:
    """Add or remove one import line in a host file's bytes, keeping every other."""

    _line: bytes

    def __new__(cls, line: str) -> Self:
        """Own ``line``, written without a line end."""
        self = super().__new__(cls)
        self._line = line.encode("utf-8")
        return self

    def added(self, text: bytes) -> bytes:
        """Return ``text`` holding the line once or more; unchanged when present.

        Raises:
            ImportLineError: the line is absent and would land in an open fence.
        """
        host = _Host(text)
        if any(bare == self._line for _, bare in host.tops()):
            return text
        return host.inserted(self._line)

    def removed(self, text: bytes) -> bytes:
        """Return ``text`` without the line.

        Raises:
            ImportLineError: a copy is inside a code block, where it is not
                removed: the line would stay in the file.
        """
        host = _Host(text)
        own = {i for i, bare in host.tops() if bare == self._line}
        for index, line in enumerate(text.splitlines()):
            if line == self._line and index not in own:
                msg = (
                    f"line {index + 1} holds {line.decode()} inside a code block, "
                    "which disable does not edit; remove that line by hand"
                )
                raise ImportLineError(msg)
        return host.without(own)
