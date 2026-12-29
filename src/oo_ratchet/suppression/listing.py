"""Find every ruff config file of a repository and list their per-file ignores."""

from __future__ import annotations

import os.path
from collections import deque
from collections.abc import Iterator
from pathlib import Path
from typing import Self

from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.presence import Presence

from .pyproject import PerFileIgnoresCounter, PyprojectError

_ROOT_CONFIG = "pyproject.toml"
_CONFIG_NAMES = frozenset({_ROOT_CONFIG, "ruff.toml", ".ruff.toml"})


class RuffIgnores:
    """Every per-file ignore written in a project's ruff configs.

    Every ``pyproject.toml``, ``ruff.toml`` and ``.ruff.toml`` counts, at any
    depth, and every file inside the project one of them reaches by ``extend``.
    Ruff itself applies only the config nearest to a file; counting them all can
    only raise the total. Each file is read once.

    An ignore is named by its pattern in the root ``pyproject.toml``, and as
    ``config:pattern`` anywhere else.
    """

    _codes: dict[str, tuple[str, ...]]

    def __new__(cls, root: Path) -> Self:
        """Read the ruff configs of the project at ``root``."""
        self = super().__new__(cls)
        base = root.absolute()
        self._codes = {}
        for path, config in cls._configs(base):
            name = path.relative_to(base).as_posix()
            prefix = "" if name == _ROOT_CONFIG else f"{name}:"
            for pattern, codes in config.codes.items():
                self._codes[prefix + pattern] = codes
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
    def _configs(cls, base: Path) -> Iterator[tuple[Path, PerFileIgnoresCounter]]:
        pending = deque(base / name for name in cls._names(base))
        seen: set[Path] = set()
        while pending:
            path = pending.popleft()
            real = path.resolve()
            if real in seen:
                continue
            seen.add(real)
            config = PerFileIgnoresCounter(path)
            if config.extends is not None:
                pending.extend(cls._extended(base, path, config.extends))
            yield path, config

    @staticmethod
    def _extended(base: Path, config: Path, written: str) -> tuple[Path, ...]:
        """Return the file ``config`` extends, if it is inside the project."""
        named = Path(os.path.expandvars(written)).expanduser()
        target = Path(os.path.normpath(config.parent / named))
        return (target,) if target.is_relative_to(base) else ()

    @classmethod
    def _names(cls, base: Path) -> list[str]:
        """Return the config files of ``base``, the root ``pyproject.toml`` first.

        At a repository root they are the files git tracks or would add, so an
        ignored virtual environment is not read. Elsewhere, such as in the tree
        exported from a base commit, the directory is walked.
        """
        governed = Presence(base / ".git").exists()
        found = cls._tracked(base) if governed else cls._walked(base)
        names = {name for name in found if Path(name).name in _CONFIG_NAMES}
        return sorted(names | {_ROOT_CONFIG}, key=lambda n: (n != _ROOT_CONFIG, n))

    @staticmethod
    def _tracked(base: Path) -> list[str]:
        args = ["ls-files", "-z", "--cached", "--others", "--exclude-standard"]
        listing = GitRepo.stateless(base).run(args)
        if listing is None:
            msg = f"git cannot list the ruff config files of {base}"
            raise PyprojectError(msg)
        return listing.split("\0")

    @classmethod
    def _walked(cls, base: Path) -> Iterator[str]:
        for directory, dirs, files in base.walk(on_error=cls._unlisted):
            # Pruned in place, so the walk never enters them.
            dirs[:] = [d for d in dirs if not cls._skipped(directory / d)]
            yield from ((directory / f).relative_to(base).as_posix() for f in files)

    @staticmethod
    def _skipped(directory: Path) -> bool:
        """Return whether a walk leaves out git's own files and environments."""
        return directory.name == ".git" or Presence(directory / "pyvenv.cfg").exists()

    @staticmethod
    def _unlisted(exc: OSError) -> None:
        msg = f"cannot read {exc.filename}: {exc.strerror or exc}"
        raise PyprojectError(msg) from exc
