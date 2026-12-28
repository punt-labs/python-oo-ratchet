"""Reads the source files a cause names: inside one root, minus hidden files."""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Sequence
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Self

from oo_ratchet.core.domain.plans import PlanRefusedError
from oo_ratchet.core.domain.sourcetext import SourceFile, SourceRead

#: Path components that are never read, whatever the caller configures.
#: A file is hidden when any component of its path matches one of these.
DEFAULT_EXCLUDE = (".env*", "*.pem", "*.key", "*secret*", ".git")


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


class _Hidden:
    """The paths never read: the fixed defaults plus the configured globs."""

    _extra: tuple[str, ...]

    def __new__(cls, extra: Sequence[str]) -> Self:
        self = super().__new__(cls)
        self._extra = tuple(_fold(g) for g in extra)
        return self

    def matches(self, path: PurePosixPath) -> bool:
        """Return whether ``path`` is hidden, case-folded and NFC-normalized."""
        folded = PurePosixPath(_fold(path.as_posix()))
        if any(fnmatchcase(p, g) for p in folded.parts for g in DEFAULT_EXCLUDE):
            return True
        return any(folded.full_match(g) for g in self._extra)


def _checked(rel: str) -> str:
    """Return ``rel`` when it is a plain relative path, else refuse it."""
    parts = rel.split("/")
    reason = (
        "empty"
        if not rel
        else "nul"
        if "\x00" in rel
        else "absolute or trailing slash or empty component"
        if "" in parts
        else "parent reference"
        if ".." in parts
        else ""
    )
    if reason:
        msg = f"unsafe source path: {reason}"
        raise PlanRefusedError(msg)
    return rel


def _resolve(root: Path, rel: str) -> Path | None:
    """Return the regular file ``rel`` names inside ``root``, ``None`` if none."""
    try:
        real = (root / rel).resolve()
    except OSError:
        msg = "unsafe source path: cannot resolve"
        raise PlanRefusedError(msg) from None
    if not real.is_relative_to(root):
        msg = "unsafe source path: resolves outside the source root"
        raise PlanRefusedError(msg)
    return real if real.is_file() else None


def _read_plain(real: Path, count: int) -> bytes:
    """Return up to ``count`` bytes of ``real``, refusing a symlink (OSError).

    O_NOFOLLOW (absent on Windows) makes the open fail if the checked file was
    replaced by a symlink; the explicit check covers platforms without it.
    """
    if real.is_symlink():
        raise OSError("symlink")
    fd = os.open(real, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as handle:
        return handle.read(count)


def _excerpt(real: Path, rel: str, budget: int) -> SourceFile:
    """Return up to ``budget`` bytes of ``real``; a note says what was cut."""
    if budget <= 0:
        return SourceFile(rel, "", "not shown: byte budget used")
    try:
        data = _read_plain(real, budget + 1)
    except OSError:
        msg = "cannot read a source file"
        raise PlanRefusedError(msg) from None
    cut = len(data) > budget
    data = data[:budget]
    if b"\x00" in data:
        return SourceFile(rel, "", "skipped: binary")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as err:
        if not (cut and err.end == len(data)):
            return SourceFile(rel, "", "skipped: not UTF-8")
        text = data[: err.start].decode("utf-8")
    note = f"truncated at {len(text.encode('utf-8'))} bytes" if cut else ""
    return SourceFile(rel, text, note)


class RootedSourceFiles:
    """The ``SourceFiles`` port over a directory tree.

    Reads only inside ``root``. A path that is empty, absolute, has a ``..`` or
    empty component, ends in a slash or holds a NUL is refused before any
    filesystem call, as is one that resolves outside the root. A path with a
    component matching ``DEFAULT_EXCLUDE``, or matching a configured glob, is
    hidden by its own name and by its symlink target's: it is never opened,
    never named, only counted. Matching is case-folded and NFC-normalized.
    Configured globs add to the defaults and cannot remove them.
    """

    _root: Path
    _hidden: _Hidden

    def __new__(cls, root: Path, exclude: Sequence[str] = ()) -> Self:
        """Read files under ``root``, hiding those that ``exclude`` names."""
        self = super().__new__(cls)
        self._root = root.resolve()
        self._hidden = _Hidden(exclude)
        return self

    def read(self, paths: Sequence[str], max_bytes: int) -> SourceRead:
        """Return the excerpts of ``paths``, at most ``max_bytes`` of text in all.

        A file that crosses the cap is cut on a character boundary and noted,
        and a later one is noted as not shown. Paths are taken in sorted order,
        so the result does not depend on the caller's order.
        """
        wanted = sorted({_checked(p) for p in paths})
        budget = max_bytes
        files: list[SourceFile] = []
        excluded = 0
        for rel in wanted:
            real, hidden = self._locate(rel)
            excluded += hidden
            if real is not None:
                file = _excerpt(real, rel, budget)
                files.append(file)
                budget -= len(file.text.encode("utf-8"))
        return SourceRead(tuple(files), excluded)

    def permits(self, rel: str) -> bool:
        """Return whether ``read`` would show the file ``rel`` names."""
        try:
            real, _ = self._locate(_checked(rel))
        except PlanRefusedError:
            return False
        return real is not None

    def _locate(self, rel: str) -> tuple[Path | None, bool]:
        """Return the file ``rel`` names (if any) and whether it is hidden."""
        if self._hidden.matches(PurePosixPath(rel)):
            return None, True
        real = _resolve(self._root, rel)
        if real is None:
            return None, False
        placed = PurePosixPath(real.relative_to(self._root).as_posix())
        return (None, True) if self._hidden.matches(placed) else (real, False)
