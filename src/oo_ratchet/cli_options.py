"""The command-line options the ``oo-ratchet`` verbs share.

Each is an :class:`inspect.Parameter` whose annotation carries its Typer
option; a verb lists the ones it reads, and Typer builds its parser from them.
"""

from __future__ import annotations

import inspect
import re
from typing import Annotated, Any, ClassVar

import typer


def option(name: str, annotation: Any, default: Any = None) -> inspect.Parameter:
    """Return one command-line parameter, keyword-only as Typer passes it."""
    return inspect.Parameter(
        name, inspect.Parameter.KEYWORD_ONLY, annotation=annotation, default=default
    )


def flag(name: str, spelling: str, text: str) -> inspect.Parameter:
    """Return one on/off option, off by default."""
    return option(
        name, Annotated[bool, typer.Option(spelling, help=text)], default=False
    )


def _text(value: str) -> str:
    """Return ``value``, the text of ``--reason``, ``--justify`` or ``--source``.

    An unquoted, empty ``$REASON`` lets the next flag become the text; the
    audit would record ``--allow-ci-write`` or ``--require-base`` as the text
    and the run would lose the flag. Quoting cannot tell the two apart, so no
    such text may start with ``--`` or be short flags such as ``-v`` or ``-hv``.
    """
    if Opt.is_flag(value):
        msg = (
            f"{value} is an option, not its text: the text may not start with --"
            " or be short flags such as -v"
        )
        raise typer.BadParameter(msg)
    return value


def _source(value: str | None) -> str | None:
    """Return ``value``, an optional ``--source``, refusing a flag as ``_text`` does."""
    if value is None:
        return None
    return _text(value)


def _path(value: str) -> str:
    """Return ``value``, a ``--file`` path, refusing a blank one."""
    if not value.strip():
        msg = "a blank path names no file"
        raise typer.BadParameter(msg)
    return value


class Opt:
    """The shared options, by name: ``Opt.BASE_REF``, ``Opt.REASON`` ..."""

    HELP_FLAGS: ClassVar[frozenset[str]] = frozenset(("-h", "--help"))
    """The options that ask for help instead of running a command."""

    GLOBAL_FLAGS: ClassVar[frozenset[str]] = frozenset(
        ("--json", "-v", "--verbose", "-q", "--quiet")
    )
    """The flags every command takes before the noun or after the verb."""

    FLAG: ClassVar[re.Pattern[str]] = re.compile(r"--.*|-[A-Za-z]+", re.DOTALL)
    """A word that spells an option: ``--`` and anything, or short flags (``-hv``)."""

    @classmethod
    def is_flag(cls, value: str) -> bool:
        """Return whether ``value`` spells an option, as :attr:`FLAG` reads it."""
        return cls.FLAG.fullmatch(value) is not None

    SRC = option(
        "src",
        Annotated[
            list[str] | None,
            typer.Argument(
                help="package directory or namespace portions "
                "(default: the configured roots)",
                show_default=False,
            ),
        ],
    )
    NAMESPACE = option(
        "namespace",
        Annotated[
            str | None,
            typer.Option(
                "--namespace",
                metavar="NS",
                help="join roots of this top-level namespace",
            ),
        ],
    )
    JSON = flag("json", "--json", "print one JSON value on stdout")
    VERBOSE = option(
        "verbose",
        Annotated[
            bool,
            typer.Option("--verbose", "-v", help="echo diagnostic logging to stderr"),
        ],
        default=False,
    )
    QUIET = option(
        "quiet",
        Annotated[
            bool, typer.Option("--quiet", "-q", help="echo only errors to stderr")
        ],
        default=False,
    )
    BASE_REF = option(
        "base_ref",
        Annotated[
            str | None,
            typer.Option("--base-ref", metavar="REF", help="comparison base commit"),
        ],
    )
    REQUIRE_BASE = flag(
        "require_base", "--require-base", "fail if the base is unresolvable"
    )
    TRIPWIRE = flag(
        "tripwire",
        "--tripwire",
        "the run after a push to main: an absent base baseline is the one-time "
        "adoption merge and passes",
    )
    ALLOW_NO_IMPROVEMENT = flag(
        "allow_no_improvement",
        "--allow-no-improvement",
        "waive the must-improve rule; regressions still fail",
    )
    ALLOW_CI_WRITE = flag(
        "allow_ci_write", "--allow-ci-write", "permit writes under CI"
    )
    ALLOW_CONFIG_CHANGE = flag(
        "allow_config_change",
        "--allow-config-change",
        "accept a layer policy that widens imports",
    )
    SOURCE = option(
        "source",
        Annotated[
            str | None,
            typer.Option(
                "--source",
                metavar="REF",
                help="the PR or issue the audit entry records",
                callback=_source,
            ),
        ],
    )
    REASON = option(
        "reason",
        Annotated[
            str,
            typer.Option(
                "--reason", help="why; the audit entry records it", callback=_text
            ),
        ],
        default=...,
    )
    JUSTIFY = option(
        "justify",
        Annotated[
            str,
            typer.Option(
                "--justify", help="why; the audit entry records it", callback=_text
            ),
        ],
        default=...,
    )
    FILE = option(
        "file",
        Annotated[
            str,
            typer.Option(
                "--file", metavar="PATH", help="the file to relax", callback=_path
            ),
        ],
        default=...,
    )
    FILES = option(
        "files",
        Annotated[
            list[str] | None,
            typer.Option(
                "--file",
                metavar="PATH",
                help="reset only this file; repeat for more (default: the whole tree)",
                parser=_path,
            ),
        ],
    )
    PER_FILE = flag("per_file", "--per-file", "add the per-file breakdown")
    CONTEXT = inspect.Parameter(
        "ctx", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=typer.Context
    )
    SOURCE_OPTIONS = (SRC, NAMESPACE)
    OUTPUT_OPTIONS = (JSON, VERBOSE, QUIET)
