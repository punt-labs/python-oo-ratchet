"""``oo-ratchet install`` and ``uninstall``: register or remove the plugin."""

from __future__ import annotations

import json
import sys
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from oo_ratchet.cli_verbs import Verb, option
from oo_ratchet.core.adapters.enablement import Enablement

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


def _install(call: Call) -> int:
    no_plugin = bool(call.values.get("no_plugin"))
    outcome = PluginInstall(SystemShell(), no_plugin=no_plugin).run()
    return _print(call, "install", outcome)


def _uninstall(call: Call) -> int:
    return _print(call, "uninstall", uninstall_plugin(SystemShell()))


def _enable(call: Call) -> int:
    guide = resources.files("oo_ratchet.setup").joinpath("guide.md").read_bytes()
    Enablement(Path.cwd()).enable(guide)
    return call.output.report(["oo-ratchet enabled"], 0, native=False)


ENABLE = Verb("", "Turn oo-ratchet on in this repository.", (), _enable, sourced=False)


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
