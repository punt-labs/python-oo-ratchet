"""``oo-ratchet <noun> <verb>``: the command tree and its entry point."""

from __future__ import annotations

import json
import sys
from itertools import takewhile
from typing import Annotated

import typer
from typer import rich_utils

from oo_ratchet import __version__
from oo_ratchet.cli_options import Opt
from oo_ratchet.cli_run import Invocation, Output, Settings
from oo_ratchet.cli_verbs import HELP_OPTIONS, Noun
from oo_ratchet.core.adapters.stopsignals import stop_signals
from oo_ratchet.coupling.cli import app as coupling_app
from oo_ratchet.design.cli import app as design_app
from oo_ratchet.doctor.cli import VERB as DOCTOR
from oo_ratchet.goal.cli import app as goal_app
from oo_ratchet.layers.cli import app as layers_app
from oo_ratchet.oo.cli import app as oo_app
from oo_ratchet.setup.cli import DISABLE, ENABLE, INSTALL, UNINSTALL
from oo_ratchet.status.cli import VERB as STATUS
from oo_ratchet.suppression.cli import app as suppressions_app

__all__ = ["app", "main"]

EPILOG = (
    "Every command takes --json, -v and -q before the noun or after the verb. "
    "Under --json stdout holds one JSON value: a verdict is its report, a show "
    "or list view is its own document, and a run that reached no verdict is "
    '{"error": ...}. Help is always text. '
    "Exit 0 passes, 1 fails a check, 2 is a usage or input error."
)

INSTALLATION = "Installation"
"""The help panel of the commands about the tool itself, listed after the gates."""

JsonFlag = Annotated[
    bool, typer.Option("--json", help="print one JSON value on stdout")
]
VerboseFlag = Annotated[
    bool, typer.Option("--verbose", "-v", help="echo diagnostic logging to stderr")
]
QuietFlag = Annotated[
    bool, typer.Option("--quiet", "-q", help="echo only errors to stderr")
]

app = typer.Typer(
    name="oo-ratchet",
    help="Quality gates that ratchet a Python package: no metric may get worse.",
    epilog=EPILOG,
    context_settings=HELP_OPTIONS,
    invoke_without_command=True,
)


@app.callback()
def root(
    ctx: typer.Context,
    *,
    as_json: JsonFlag = False,
    verbose: VerboseFlag = False,
    quiet: QuietFlag = False,
) -> None:
    """Keep the global flags for the command; with no command, print the help."""
    ctx.obj = Settings().merged({"json": as_json, "verbose": verbose, "quiet": quiet})
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit(0)


for _noun in (oo_app, coupling_app, suppressions_app, layers_app, design_app, goal_app):
    app.add_typer(_noun)

for _name, _verb in (
    ("status", STATUS),
    ("enable", ENABLE),
    ("disable", DISABLE),
    ("install", INSTALL),
    ("uninstall", UNINSTALL),
    ("doctor", DOCTOR),
):
    app.command(_name, help=_verb.help, rich_help_panel=INSTALLATION)(
        Noun(_name, _verb.help, ()).handler(_verb)
    )


@app.command("version", rich_help_panel=INSTALLATION)
def version(
    ctx: typer.Context,
    *,
    as_json: JsonFlag = False,
    verbose: VerboseFlag = False,
    quiet: QuietFlag = False,
) -> None:
    """Print the installed version as one line: oo-ratchet <version>.

    With --json: {"name": "oo-ratchet", "version": "<version>"}.
    """
    flags = {"json": as_json, "verbose": verbose, "quiet": quiet}
    if Settings.of(ctx).merged(flags).json:
        typer.echo(json.dumps({"name": "oo-ratchet", "version": __version__}))
    else:
        typer.echo(f"oo-ratchet {__version__}")


def _options(args: list[str]) -> list[str]:
    """Return the words before a ``--``: after it every word is a path."""
    return list(takewhile(lambda arg: arg != "--", args))


def _placement(exc: typer.TyperException) -> str:
    """Return where a global flag goes, when ``exc`` refused one; else nothing."""
    flag = getattr(exc, "option_name", None)
    if flag not in Opt.GLOBAL_FLAGS:
        return ""
    return f"{flag} goes before the noun or after the verb.\n"


def _usage_error(exc: typer.TyperException, args: list[str]) -> int:
    """Report a usage error on stderr, and as JSON when asked; return its code."""
    sys.stderr.write(
        f"oo-ratchet: error: {exc.format_message()}\n{_placement(exc)}"
        "Run oo-ratchet -h, or the command with -h, for its usage.\n"
    )
    if "--json" in _options(args):
        Output.error(exc.format_message())
    return exc.exit_code


def _exit_code(result: object, args: list[str], *, ran: bool) -> int:
    """Return a command's exit code; a command that returned nothing passed.

    Help is answered before any verb runs, so its usage event is recorded
    here. A ``-h`` that a verb took as an option's value is not help: the verb
    ``ran`` and recorded its own event.
    """
    code = result if isinstance(result, int) else 0
    return Invocation.answered(args, code) if _asked_help(args, ran=ran) else code


def _asked_help(args: list[str], *, ran: bool) -> bool:
    """Return whether ``args`` asked for help: a help flag, and no verb ran."""
    return not ran and not Opt.HELP_FLAGS.isdisjoint(_options(args))


_NESTING = 20_000
"""How deep calls may nest: Python walks ``a + b + c`` one call deeper per term."""


def main(argv: list[str] | None = None) -> int:
    """Run the command ``argv`` names (``sys.argv[1:]`` when None); return its code.

    A usage error exits 2 with its message on stderr; under ``--json`` stdout
    also holds one ``{"error": ...}`` object. Ctrl-C exits 130, the shell's code
    for an interrupt. SIGTERM and SIGHUP clean up as Ctrl-C does, then raise
    ``SystemExit`` with 143 and 129. An aborted prompt exits 1. Help and a usage
    error record the usage event of the command they name, as a run does.
    """
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, _NESTING))
    try:
        with stop_signals():
            return _run(sys.argv[1:] if argv is None else argv)
    finally:
        sys.setrecursionlimit(limit)


def _run(args: list[str]) -> int:
    """Run the command line ``args`` and return its exit code.

    Typer forces a terminal, and so ANSI colour, whenever ``GITHUB_ACTIONS``
    is set, even when stdout is a pipe. Help is always text, so Rich decides
    from the stream itself; it still honours ``FORCE_COLOR``.
    """
    rich_utils.FORCE_TERMINAL = None
    started = Invocation.started()
    try:
        result = app(args, prog_name="oo-ratchet", standalone_mode=False)
    except typer.TyperException as exc:
        return Invocation.answered(args, _usage_error(exc, args))
    except typer.Abort:
        return 1
    return _exit_code(result, args, ran=Invocation.started() > started)


if __name__ == "__main__":
    sys.exit(main())
