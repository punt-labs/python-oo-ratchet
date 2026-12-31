"""The options one gate verb runs with, built from its command-line values."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any, Self, cast

from .source_set import Source, SourceSelection
from .sources import Sources

_RENAMED = {"file": "relax", "files": "rebaseline_files", "per_file": "threshold"}
"""Command-line value names whose option field has another name."""


def _frozen(value: object) -> object:
    """Return a repeated option's list as a tuple; any other value as given."""
    return tuple(cast("list[str]", value)) if isinstance(value, list) else value


@dataclass(frozen=True, slots=True)
class GateOptions:
    """The options of one gate verb.

    The verb sets its action field (``check``, ``update`` ...); an option the
    verb does not offer keeps its default.
    """

    src: Source
    check: bool = False
    update: bool = False
    reconcile: bool = False
    rebaseline: bool = False
    log: bool = False
    json: bool = False
    threshold: bool = False
    audit_completeness: bool = False
    suggest: bool = False
    relax: str | None = None
    rebaseline_files: tuple[str, ...] | None = None
    justify: str = ""
    reason: str = ""
    base_ref: str | None = None
    require_base: bool = False
    allow_no_improvement: bool = False
    tripwire: bool = False
    allow_ci_write: bool = False
    allow_config_change: bool = False
    source: str | None = None
    advise: bool = False
    next: int | None = None
    cause: str | None = None
    all: bool = False
    since: str | None = None
    dry_run_prompt: bool = False
    shortlist: bool = False
    fail_on_loosened: bool = False

    @property
    def roots(self) -> tuple[Path, ...]:
        """Return the directories or files of the selected source."""
        return SourceSelection(self.src).roots

    @property
    def anchor(self) -> Path:
        """Return the physical path of the selected source."""
        return SourceSelection.path(self.src)

    @property
    def judges(self) -> bool:
        """Return whether the action judges or writes recorded state.

        The views (``show``, ``log``, ``suggest``) do neither.
        """
        switches = (self.check, self.update, self.reconcile, self.rebaseline)
        return any((*switches, self.audit_completeness)) or bool(self.named_files)

    @property
    def named_files(self) -> tuple[str, ...]:
        """Return the files ``relax`` or ``rebaseline --file`` names."""
        relaxed = () if self.relax is None else (self.relax,)
        return (*relaxed, *(self.rebaseline_files or ()))

    @property
    def present(self) -> bool:
        """Return whether the source is there; "cannot tell" stops the scan."""
        return Sources.present(self.anchor)

    @classmethod
    def of(cls, src: Source, values: Mapping[str, Any]) -> Self:
        """Build options for ``src`` from a verb's values, by field name.

        A value with no option field (``json``, ``verbose`` ...) belongs to the
        output and is ignored here. A repeated ``--file`` becomes a tuple.
        """
        given = {_RENAMED.get(name, name): value for name, value in values.items()}
        chosen: dict[str, Any] = {
            f.name: _frozen(given[f.name]) for f in fields(cls)[1:] if f.name in given
        }
        return replace(cls(src=src), **chosen)

    @staticmethod
    def select(paths: list[str] | None, namespace: str | None) -> Source:
        """Return the source ``paths`` and ``namespace`` select.

        Raises:
            ValueError: the selection is invalid (a bad namespace, roots
                without one, or paths that cannot be joined).
            OSError: a path cannot be read.
        """
        selected = Sources.select(paths or [], namespace)
        return SourceSelection(selected) if isinstance(selected, Sources) else selected
