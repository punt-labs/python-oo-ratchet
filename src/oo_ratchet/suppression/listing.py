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
    """Every per-file ignore written in the ruff configs of one repository state.

    Every listed ``pyproject.toml``, ``ruff.toml`` and ``.ruff.toml`` counts, at
    any depth, and every listed file one of them reaches by ``extend``. Ruff
    itself applies only the config nearest to a file; counting them all can only
    raise the total. Each file is read once. Nothing unlisted is read.

    An ignore is named by its pattern in the root ``pyproject.toml``, and as
    ``config:pattern`` anywhere else.
    """

    _codes: dict[str, tuple[str, ...]]

    def __new__(cls, snapshot: Snapshot) -> Self:
        """Read the ruff configs of ``snapshot``."""
        self = super().__new__(cls)
        self._codes = {}
        for name, config in cls._configs(snapshot):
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
        cls, snapshot: Snapshot
    ) -> Iterator[tuple[str, PerFileIgnoresCounter]]:
        listed = (
            name
            for name in snapshot.names()
            if PurePosixPath(name).name in _CONFIG_NAMES
        )
        # The root pyproject.toml first, so that it keeps its bare patterns.
        pending = deque(sorted(listed, key=lambda n: (n != _ROOT_PYPROJECT, n)))
        seen: set[str] = set()
        while pending:
            name = pending.popleft()
            real = cls._real(snapshot, name)
            if real is None:
                cls._require_nothing(snapshot, name)
                continue
            if real in seen:
                continue
            seen.add(real)
            config = cls._parsed(snapshot, name, real)
            if config is None:
                continue
            if config.extends is not None:
                pending.extend(cls._extended(snapshot, name, config.extends))
            yield name, config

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
    def _extended(snapshot: Snapshot, config: str, written: str) -> tuple[str, ...]:
        """Return the listed file ``config`` extends.

        In the work tree, a target that is not a listed file is an error: the
        base commit could not be read the same way.
        """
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
