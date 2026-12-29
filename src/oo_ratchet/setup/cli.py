"""The commands that set oo-ratchet up: a repository and the plugin.

``enable`` and ``disable`` act on the repository holding the working directory;
``install`` and ``uninstall`` register or remove the Claude Code plugin.
"""

from __future__ import annotations

import json
import sys
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from oo_ratchet.cli_verbs import Verb, option
from oo_ratchet.core.adapters.enablement import Enablement, EnablementError

from .plugin import PluginInstall, uninstall_plugin
from .process import SystemShell

if TYPE_CHECKING:
    from oo_ratchet.cli_verbs import Call

    from .plugin import Outcome

NO_PLUGIN = option(
    "no_plugin",
    Annotated[
        bool,
        typer.Option(
            "--no-plugin", help="install only the CLI; skip the Claude Code plugin"
        ),
    ],
    default=False,
)


def _print(call: Call, command: str, outcome: Outcome) -> int:
    """Print ``outcome`` and return 0, or 1 when it failed.

    A failure goes to stderr in both modes; under ``--json`` the ``{"error": ...}``
    object goes to stdout as well.
    """
    if not outcome.ok:
        sys.stderr.write(f"oo-ratchet {command}: error: {outcome.message}\n")
    if call.output.json:
        sys.stdout.write(json.dumps(outcome.as_json()) + "\n")
    elif outcome.ok:
        sys.stdout.write(outcome.message + "\n")
    return int(not outcome.ok)


def _refused(call: Call, message: str) -> int:
    """Report a repository that cannot be changed: exit 2, an input error."""
    sys.stderr.write(f"oo-ratchet: error: {message}\n")
    if call.output.json:
        call.output.error(message)
    return 2


def _switch(call: Call, *, on: bool) -> int:
    """Turn oo-ratchet on or off in the repository holding the working directory."""
    guide = resources.files("oo_ratchet.setup").joinpath("guide.md")
    try:
        repository = Enablement.holding(Path.cwd())
        done = repository.enable(guide.read_bytes()) if on else repository.disable()
    except EnablementError as exc:
        return _refused(call, str(exc))
    lines = [json.dumps(done.as_json())] if call.output.json else done.lines()
    return call.output.report(lines, 0, native=True)


def _enable(call: Call) -> int:
    return _switch(call, on=True)


def _disable(call: Call) -> int:
    return _switch(call, on=False)


def _install(call: Call) -> int:
    no_plugin = bool(call.values.get("no_plugin"))
    outcome = PluginInstall(SystemShell(), no_plugin=no_plugin).run()
    return _print(call, "install", outcome)


def _uninstall(call: Call) -> int:
    return _print(call, "uninstall", uninstall_plugin(SystemShell()))


ENABLE = Verb(
    "",
    "Turn oo-ratchet on in this git repository: deposit the agent guide "
    ".punt-labs/oo-ratchet/CLAUDE.md, write the marker .punt-labs/oo-ratchet/enabled "
    "and import the guide from CLAUDE.md. Runs no git; exit 2 when it cannot.",
    (),
    _enable,
    sourced=False,
)
DISABLE = Verb(
    "",
    "Turn oo-ratchet off in this git repository: remove the import line from "
    "CLAUDE.md and the enabled marker. The guide, baselines and audit files stay. "
    "Runs no git; exit 2 when it cannot.",
    (),
    _disable,
    sourced=False,
)
INSTALL = Verb(
    "",
    "Register the Claude Code plugin oo-ratchet@punt-labs at user scope. Skipped "
    "with --no-plugin, OO_RATCHET_NO_PLUGIN=1, or without claude or git; exit 1 "
    "when a claude command fails.",
    (NO_PLUGIN,),
    _install,
    sourced=False,
)
UNINSTALL = Verb(
    "",
    "Remove the Claude Code plugin oo-ratchet@punt-labs when it is installed at "
    "user scope, then the punt-labs marketplace when no punt-labs plugin is "
    "left; exit 1 when claude fails to list or remove either.",
    (),
    _uninstall,
    sourced=False,
)
