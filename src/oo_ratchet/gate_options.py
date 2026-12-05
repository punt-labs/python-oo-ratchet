"""The one command line every ratchet gate parses."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any, Self

from .source_set import Source, SourceSelection
from .sources import Sources


class Kind(Enum):
    """How a flag's raw value becomes an option field."""

    SWITCH = "switch"
    TEXT = "text"
    OPTIONAL = "optional"
    COUNT = "count"
    PATHS = "paths"


def _read_paths(raw: Any) -> Any:
    if raw is None:
        return raw
    return tuple(p.strip() for p in raw.split(",") if p.strip())


_READERS: dict[Kind, Callable[[Any], Any]] = {
    Kind.SWITCH: bool,
    Kind.TEXT: lambda raw: raw or "",
    Kind.OPTIONAL: lambda raw: raw,
    Kind.COUNT: lambda raw: raw,
    Kind.PATHS: _read_paths,
}


@dataclass(frozen=True, slots=True)
class Flag:
    """One command-line flag: its spelling, help and the field it fills."""

    name: str
    kind: Kind
    help: str
    metavar: str | None = None

    @property
    def dest(self) -> str:
        """Return the option field this flag fills."""
        return self.name.removeprefix("--").replace("-", "_")

    def arguments(self) -> dict[str, Any]:
        """Return the keyword arguments argparse registers this flag with."""
        if self.kind is Kind.SWITCH:
            return {"action": "store_true", "help": self.help}
        if self.kind is Kind.TEXT:
            return {"default": "", "help": self.help}
        if self.kind is Kind.COUNT:
            return {"type": int, "metavar": self.metavar, "help": self.help}
        return {"metavar": self.metavar, "help": self.help}

    def read(self, ns: argparse.Namespace) -> Any:
        """Return this flag's field value from a parsed namespace."""
        return _READERS[self.kind](getattr(ns, self.dest))


@dataclass(frozen=True, slots=True)
class Needs:
    """A modifier that is an error unless one of the named actions is chosen."""

    fields: tuple[str, ...]
    unless: tuple[str, ...]
    message: str

    def violated(self, ns: argparse.Namespace) -> bool:
        """Return whether a modifier is set while no required action is."""
        return self._any(ns, self.fields) and not self._any(ns, self.unless)

    @staticmethod
    def _any(ns: argparse.Namespace, fields: tuple[str, ...]) -> bool:
        return any(getattr(ns, f) not in (None, False) for f in fields)


@dataclass(frozen=True, slots=True)
class _Demands:
    """An action that is an error unless a text modifier is non-blank."""

    action: str
    field: str
    message: str

    def violated(self, ns: argparse.Namespace) -> bool:
        """Return whether the action is chosen with the modifier blank."""
        chosen = getattr(ns, self.action, None) not in (None, False)
        return chosen and not (getattr(ns, self.field, None) or "").strip()


@dataclass(frozen=True, slots=True)
class _NamesPaths:
    """A path-list action that is an error when its list names no path."""

    action: str
    message: str

    def violated(self, ns: argparse.Namespace) -> bool:
        """Return whether the action is chosen with an empty list (``,``)."""
        raw = getattr(ns, self.action, None)
        return raw is not None and not _read_paths(raw)


_REASON_REQUIRED = (
    _Demands(
        "rebaseline_files",
        "reason",
        "--rebaseline-files requires a non-blank --reason TEXT",
    ),
)
"""Every reset and every bless says why; the audit line records it.

Every gate's command line obeys these; a gate without the action is unaffected.
"""


@dataclass(frozen=True, slots=True)
class GateSpec:
    """One gate's command line: its name, actions, modifiers and constraints."""

    prog: str
    description: str
    actions: tuple[Flag, ...]
    modifiers: tuple[Flag, ...]
    needs: tuple[Needs, ...] = ()
    name: str = ""
    """The gate's name: its ``[tool.oo-ratchet.<name>]`` table holds its mode."""

    def parser(self) -> argparse.ArgumentParser:
        """Build the gate's parser; the actions are mutually exclusive."""
        parser = argparse.ArgumentParser(prog=self.prog, description=self.description)
        GateOptions.add_source(parser)
        if self.actions:  # argparse 3.13 rejects an empty exclusive group
            group = parser.add_mutually_exclusive_group()
            for flag in self.actions:
                group.add_argument(flag.name, **flag.arguments())
        for flag in self.modifiers:
            parser.add_argument(flag.name, **flag.arguments())
        return parser


@dataclass(frozen=True, slots=True)
class GateOptions:
    """Parsed command-line options for one gate invocation.

    A flag the gate does not offer keeps its default.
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

    @property
    def anchor(self) -> Path:
        """Return the physical path of the selected source."""
        return SourceSelection.path(self.src)

    @property
    def judges(self) -> bool:
        """Return whether the action judges or writes recorded state.

        The views (the default table, ``--json``, ``--log``, ``--suggest``)
        do neither.
        """
        switches = (self.check, self.update, self.reconcile, self.rebaseline)
        return any((*switches, self.audit_completeness)) or bool(self.named_files)

    @property
    def named_files(self) -> tuple[str, ...]:
        """Return the files ``--relax`` or ``--rebaseline-files`` names."""
        relaxed = () if self.relax is None else (self.relax,)
        return (*relaxed, *(self.rebaseline_files or ()))

    @property
    def present(self) -> bool:
        """Return whether the source is there; "cannot tell" stops the scan."""
        return Sources.present(self.anchor)

    @classmethod
    def parse(cls, spec: GateSpec, argv: list[str] | None = None) -> Self:
        """Build options from ``argv`` (defaults to ``sys.argv``)."""
        parser = spec.parser()
        ns = cls.namespace(parser, argv)
        rules: tuple[Needs | _Demands | _NamesPaths, ...] = (
            *spec.needs,
            *_REASON_REQUIRED,
            _NamesPaths(
                "rebaseline_files", "--rebaseline-files requires at least one path"
            ),
        )
        for rule in rules:
            if rule.violated(ns):
                parser.error(rule.message)
        fields: dict[str, Any] = {
            f.dest: f.read(ns) for f in (*spec.actions, *spec.modifiers)
        }
        return replace(cls(src=ns.src), **fields)

    @staticmethod
    def add_source(parser: argparse.ArgumentParser) -> None:
        """Add the source arguments shared by every gate."""
        parser.add_argument(
            "src", nargs="*", help="package directory or namespace portions"
        )
        parser.add_argument(
            "--namespace", help="join roots of this top-level namespace"
        )

    @staticmethod
    def namespace(
        parser: argparse.ArgumentParser, argv: list[str] | None
    ) -> argparse.Namespace:
        """Parse ``argv``; ``src`` is a legacy Path or a validated selection."""
        ns = parser.parse_args(argv)
        try:
            ns.src = Sources.select(ns.src, ns.namespace)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        if isinstance(ns.src, Sources):
            ns.src = SourceSelection(ns.src)
        return ns
