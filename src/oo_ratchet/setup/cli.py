"""``oo-ratchet install`` and ``uninstall``: register or remove the plugin."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING, Annotated

import typer

from oo_ratchet.cli_verbs import Verb, option

from .plugin import PluginInstall, PluginUninstall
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


def _print(call: Call, outcome: Outcome) -> int:
    """Print ``outcome`` and return 0, or 1 when it failed."""
    if call.output.json:
        sys.stdout.write(json.dumps(outcome.as_json()) + "\n")
    elif outcome.ok:
        sys.stdout.write(outcome.message + "\n")
    else:
        sys.stderr.write(f"oo-ratchet: error: {outcome.message}\n")
    return 0 if outcome.ok else 1


def _install(call: Call) -> int:
    no_plugin = bool(call.values.get("no_plugin"))
    return _print(call, PluginInstall(SystemShell(), no_plugin=no_plugin).run())


def _uninstall(call: Call) -> int:
    return _print(call, PluginUninstall(SystemShell()).run())


INSTALL = Verb(
    "",
    "Register the Claude Code plugin oo-ratchet@punt-labs. Skipped with "
    "--no-plugin, OO_RATCHET_NO_PLUGIN=1, or without claude or git; exit 1 "
    "when a claude command fails.",
    (NO_PLUGIN,),
    _install,
    sourced=False,
)
UNINSTALL = Verb(
    "",
    "Remove the Claude Code plugin oo-ratchet@punt-labs when it is installed; "
    "exit 1 when claude fails to remove it.",
    (),
    _uninstall,
    sourced=False,
)
