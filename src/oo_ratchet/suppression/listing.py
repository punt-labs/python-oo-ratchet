"""Find every ruff config file git lists and name its per-file ignores."""

from __future__ import annotations

import logging
import os.path
from collections import deque
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Self

from oo_ratchet.core.adapters.snapshot import Snapshot, real_path

from .pyproject import (
    PerFileIgnoresCounter,
    PyprojectError,
    UnparseableError,
    expanded,
)

_ROOT_PYPROJECT = "pyproject.toml"
_CONFIG_NAMES = frozenset({_ROOT_PYPROJECT, "ruff.toml", ".ruff.toml"})
_IGNORE_WORDS = (b"per-file-ignores", b"extend")
_LOG = logging.getLogger(__name__)


class RuffIgnores:
    """Every per-file ignore of the ruff configs that govern the scanned source.

    Ruff applies to a file the closest config in its directory or above. So a
    listed ``pyproject.toml``, ``ruff.toml`` or ``.ruff.toml`` counts when it is
    above a scanned path or inside one, every one of them, not only the closest.
    Each listed name counts, though two be links to one file. A listed file one
    of them reaches by ``extend`` counts too, wherever it is, and once. Nothing
    else is read.

    An ignore is named by its pattern in the root ``pyproject.toml``, and as
    ``config:pattern`` anywhere else.
    """

    _codes: dict[str, tuple[str, ...]]

    def __new__(cls, snapshot: Snapshot, scanned: tuple[PurePosixPath, ...]) -> Self:
        """Read the configs of ``snapshot`` that govern the ``scanned`` paths."""
        self = super().__new__(cls)
        self._codes = {}
        for name, config in cls._configs(snapshot, scanned):
            prefix = "" if name == _ROOT_PYPROJECT else f"{name}:"
            for pattern, codes in config.codes.items():
                key = prefix + pattern
                self._codes[key] = self._codes.get(key, ()) + codes
        return self

    @property
    def total(self) -> int:
        """Return the total number of per-file-ignore rule codes."""
        return sum(len(codes) for codes in self._codes.values())

    @property
    def breakdown(self) -> dict[str, int]:
        """Return the code count per ignore name."""
        return {name: len(codes) for name, codes in self._codes.items()}

    @property
    def codes(self) -> dict[str, tuple[str, ...]]:
        """Return the rule codes under each ignore name."""
        return dict(self._codes)

    @classmethod
    def _configs(
        cls, snapshot: Snapshot, scanned: tuple[PurePosixPath, ...]
    ) -> Iterator[tuple[str, PerFileIgnoresCounter]]:
        pending = deque((name, False) for name in cls._governing(snapshot, scanned))
        seen: set[str] = set()
        while pending:
            name, extended = pending.popleft()
            real = cls._real(snapshot, name)
            if real is None:
                cls._require_nothing(snapshot, name)
                continue
            if extended and real in seen:
                continue
            seen.add(real)
            config = cls._parsed(snapshot, name, real)
            if config is None:
                continue
            found = cls._extended(snapshot, name, config.extends)
            pending.extend((target, True) for target in found)
            yield name, config

    @staticmethod
    def _governing(snapshot: Snapshot, scanned: tuple[PurePosixPath, ...]) -> list[str]:
        """Return the listed configs ruff can apply to a file under ``scanned``.

        The root ``pyproject.toml`` is first, so that it keeps its bare patterns.
        """
        found = (
            name
            for name in snapshot.names()
            if (config := PurePosixPath(name)).name in _CONFIG_NAMES
            and any(
                path.is_relative_to(config.parent) or config.parent.is_relative_to(path)
                for path in scanned
            )
        )
        return sorted(found, key=lambda n: (n != _ROOT_PYPROJECT, n))

    @staticmethod
    def _real(snapshot: Snapshot, name: str) -> str | None:
        """Return the listed file ``name`` leads to; "cannot tell" is an error."""
        try:
            return real_path(snapshot, name)
        except OSError as exc:
            msg = f"cannot read {snapshot.label(name)}: {exc}"
            raise PyprojectError(msg) from exc

    @staticmethod
    def _require_nothing(snapshot: Snapshot, name: str) -> None:
        """Raise for a config ruff can read that leads to no listed file."""
        if snapshot.editable and snapshot.holds(name):
            msg = f"{snapshot.label(name)} leads to a file git does not list"
            raise PyprojectError(msg)

    @staticmethod
    def _parsed(
        snapshot: Snapshot, name: str, real: str
    ) -> PerFileIgnoresCounter | None:
        """Return the config, ``None`` for one that cannot carry an ignore.

        Ruff reads some files this parser refuses, so only a file below the root
        without the words an ignore needs counts 0.
        """
        label = snapshot.label(name)
        try:
            data = snapshot.read(real)
        except OSError as exc:
            msg = f"cannot read {label}: {exc}"
            raise PyprojectError(msg) from exc
        try:
            return PerFileIgnoresCounter(data, name, label)
        except UnparseableError as exc:
            if name in _CONFIG_NAMES:  # a config at the root
                raise
            if any(word in data for word in _IGNORE_WORDS):
                msg = (
                    f"{exc}; ruff may read it, and it names per-file-ignores or extend"
                )
                raise PyprojectError(msg) from exc
            _LOG.warning("%s; it names no ignore, so it counts 0", exc)
            return None

    @staticmethod
    def _extended(
        snapshot: Snapshot, config: str, written: str | None
    ) -> tuple[str, ...]:
        """Return the listed file ``config`` extends.

        In the work tree, a target that is not a listed file is an error: the
        base commit could not be read the same way.
        """
        if written is None:
            return ()
        named = expanded(written)
        if named is not None:
            beside = snapshot.root / PurePosixPath(config).parent
            target = Path(os.path.normpath(beside / named))
            if target.is_relative_to(snapshot.root):
                name = target.relative_to(snapshot.root).as_posix()
                if RuffIgnores._real(snapshot, name) is not None:
                    return (name,)
        if snapshot.editable:
            msg = (
                f"{snapshot.label(config)} extends {written!r}, which is not a file "
                "git lists: it is missing, ignored, outside the repository, or "
                "names a variable that cannot be expanded"
            )
            raise PyprojectError(msg)
        return ()
