"""Per-repository coupling settings read from ``[tool.oo-ratchet.coupling]``.

``mode`` (``advise`` or ``enforce``) is read by the command, not here.

Two settings let an adopting repository say what the strict defaults cannot:

``caps`` maps an exact repository-relative path to per-metric absolute caps,
for a wiring hub whose job is to import many modules::

    [tool.oo-ratchet.coupling.caps]
    "src/pkg/facade.py" = { efferent_coupling = 20 }

``stateless-values`` picks which classes LCOM skips as stateless values:
``"dataclass"`` (default) skips only a ``@dataclass`` or ``__slots__ = ()``
marker that stores no instance state; ``"any"`` skips every class that stores
no private ``self._*`` state, whatever its shape.
"""

from __future__ import annotations

import logging
import math
import posixpath
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Self

from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.presence import Presence
from oo_ratchet.core.domain.parsed import is_table

from .thresholds import COUPLING_METRICS

STATELESS_MODES = frozenset({"dataclass", "any"})

_LOG = logging.getLogger(__name__)


class CouplingConfigError(Exception):
    """``[tool.oo-ratchet.coupling]`` is unreadable or malformed."""


@dataclass(frozen=True, slots=True)
class CouplingConfig:
    """Validated coupling settings for one repository."""

    caps: dict[str, dict[str, float]] = field(
        default_factory=dict[str, dict[str, float]]
    )
    stateless_values: str = "dataclass"
    unreadable: bool = False

    @classmethod
    def load(cls, root: Path) -> Self:
        """Read ``root/pyproject.toml``; absent file or table means defaults."""
        path = root / "pyproject.toml"
        try:
            if not Presence(path).is_file():
                return cls()
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:  # decode and TOML errors included
            msg = f"cannot read {path}: {exc}"
            raise CouplingConfigError(msg) from exc
        return cls._from_document(data, str(path))

    @classmethod
    def at_base(cls, root: Path, base_ref: str | None) -> Self:
        """Read the ``pyproject.toml`` committed at the comparison base.

        Defaults without a base or without the file there. A file there that
        cannot be parsed is marked ``unreadable``: nobody knows what it
        capped, so the caller must hold every value, which still lets a change
        repair it. A cap follows its file through a rename. A git failure
        raises, as does a committed file that is not UTF-8.
        """
        repo = GitRepo.stateless(root)
        ref = repo.resolve(base_ref)
        if ref is None:
            return cls()
        committed = cls._committed(repo.show(ref, "pyproject.toml"))
        return committed._following(repo.changes_since(ref).renames)

    @classmethod
    def _committed(cls, text: str | None) -> Self:
        if text is None:
            return cls()
        try:
            return cls._from_document(tomllib.loads(text), "committed pyproject.toml")
        except (ValueError, CouplingConfigError) as exc:
            _LOG.warning("committed pyproject.toml unreadable: %s", exc)
            return cls(unreadable=True)

    def _following(self, renames: dict[str, str]) -> Self:
        """Return these caps under the new names of renamed files."""
        moved = {
            new: self._tighter(self.caps[old], self.caps.get(new, {}))
            for new, old in renames.items()
            if old in self.caps
        }
        return replace(self, caps={**self.caps, **moved})

    @staticmethod
    def _tighter(first: dict[str, float], second: dict[str, float]) -> dict[str, float]:
        """Return both sets of caps, the lower one where they share a metric."""
        return second | {m: min(v, second.get(m, v)) for m, v in first.items()}

    @classmethod
    def _from_document(cls, data: dict[str, object], origin: str) -> Self:
        table: object = data
        for key in ("tool", "oo-ratchet", "coupling"):
            if not is_table(table):
                msg = f"{origin}: [tool.oo-ratchet.coupling] path is not a table"
                raise CouplingConfigError(msg)
            table = table.get(key, {})
        if not is_table(table):
            msg = "[tool.oo-ratchet.coupling] must be a table"
            raise CouplingConfigError(msg)
        return cls.from_table(table)

    @classmethod
    def from_table(cls, table: dict[str, object]) -> Self:
        """Validate a parsed ``[tool.oo-ratchet.coupling]`` table."""
        unknown = set(table) - {"caps", "stateless-values", "mode"}
        if unknown:
            msg = f"unknown [tool.oo-ratchet.coupling] keys: {sorted(unknown)}"
            raise CouplingConfigError(msg)
        mode = table.get("stateless-values", "dataclass")
        if not isinstance(mode, str) or mode not in STATELESS_MODES:
            msg = f"stateless-values must be one of {sorted(STATELESS_MODES)}"
            raise CouplingConfigError(msg)
        return cls(caps=cls._parse_caps(table.get("caps", {})), stateless_values=mode)

    @staticmethod
    def _parse_caps(raw: object) -> dict[str, dict[str, float]]:
        if not is_table(raw):
            msg = "[tool.oo-ratchet.coupling.caps] must be a table"
            raise CouplingConfigError(msg)
        caps: dict[str, dict[str, float]] = {}
        for path, metrics in raw.items():
            if not is_table(metrics) or not metrics:
                msg = f"caps for {path!r} must be a non-empty table of metric caps"
                raise CouplingConfigError(msg)
            caps[CouplingConfig._normalize(path)] = {
                metric: CouplingConfig._cap_value(path, metric, value)
                for metric, value in metrics.items()
            }
        return caps

    @staticmethod
    def _cap_value(path: str, metric: str, value: object) -> float:
        if metric not in COUPLING_METRICS:
            msg = f"caps for {path!r}: unknown metric {metric!r}"
            raise CouplingConfigError(msg)
        if isinstance(value, bool) or not isinstance(value, int | float):
            msg = f"caps for {path!r}: {metric} must be a number"
            raise CouplingConfigError(msg)
        try:
            number = float(value)
        except OverflowError:
            number = math.inf
        if not math.isfinite(number):
            msg = f"caps for {path!r}: {metric} must be a finite number"
            raise CouplingConfigError(msg)
        return number

    @staticmethod
    def _normalize(path: str) -> str:
        """Return ``path`` in the scorer's repo-relative POSIX key form."""
        norm = posixpath.normpath(path.replace("\\", "/")) if path else ""
        if not CouplingConfig._is_relative(norm):
            msg = f"caps path {path!r} must be repository-relative"
            raise CouplingConfigError(msg)
        return norm

    @staticmethod
    def _is_relative(norm: str) -> bool:
        """Return True for a normalized path inside the repository root."""
        if norm in ("", ".", "..") or norm.startswith(("/", "../")):
            return False
        return not (len(norm) > 1 and norm[1] == ":")
