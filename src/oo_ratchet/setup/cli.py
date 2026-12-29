"""The commands that set oo-ratchet up: a repository and the plugin.

``enable`` and ``disable`` act on the repository holding the working directory;
``install`` and ``uninstall`` register or remove the Claude Code plugin.
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from oo_ratchet.cli_verbs import Verb, option
from oo_ratchet.core.adapters.enablement import Enablement, EnablementError
from oo_ratchet.core.application.enablement_plan import DisablePlan, EnablePlan
from oo_ratchet.core.domain.scope import Scope

from .plugin import PluginInstall, PluginSwitch, uninstall_plugin
from .process import SystemShell

if TYPE_CHECKING:
    from oo_ratchet.cli_verbs import Call
    from oo_ratchet.core.adapters.enablement import Switched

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


SCOPE = option(
    "scope",
    Annotated[
        Scope,
        typer.Option(
            "--scope",
            help="local: this checkout only, nothing to commit; "
            "project: committed, for everyone",
        ),
    ],
    default=Scope.LOCAL,
)


def _refused(call: Call, message: str) -> int:
    """Report a repository that cannot be changed: exit 2, an input error."""
    sys.stderr.write(f"oo-ratchet: error: {message}\n")
    if call.output.json:
        call.output.error(message)
    return 2


CLEAR_OPT_OUT = option(
    "clear_opt_out",
    Annotated[
        bool,
        typer.Option(
            "--clear-opt-out",
            help="lift the project's opt-out, then enable; needs --scope project",
        ),
    ],
    default=False,
)
OPT_OUT = option(
    "opt_out",
    Annotated[
        bool,
        typer.Option(
            "--opt-out",
            help="also commit that the project stays off; needs --scope project",
        ),
    ],
    default=False,
)


REFRESH = option(
    "refresh",
    Annotated[
        bool,
        typer.Option(
            "--refresh",
            help="rewrite a deposited guide that differs from this version's",
        ),
    ],
    default=False,
)


def _switch(call: Call, *, on: bool) -> int:
    """Turn oo-ratchet on or off in the repository holding the working directory."""
    guide = resources.files("oo_ratchet.setup").joinpath("guide.md")
    scope = Scope(call.values["scope"])
    try:
        repository = Enablement.holding(Path.cwd())
        plan = (
            EnablePlan(
                guide.read_bytes(),
                scope,
                refresh=bool(call.values.get("refresh")),
                clear_opt_out=bool(call.values.get("clear_opt_out")),
            )
            if on
            else DisablePlan(scope, opt_out=bool(call.values.get("opt_out")))
        )
        switch = PluginSwitch(
            SystemShell(cwd=repository.root),
            scope.value,
            repository.root / scope.settings,
        )
        done, outcome = repository.switch(plan, lambda: switch.turn(on=on))
    except EnablementError as exc:
        return _refused(call, str(exc))
    sys.stderr.write(done.warning())
    return _report(call, done, outcome)


def _report(call: Call, done: Switched, switch: Outcome) -> int:
    """Print what changed and the plugin's state; return 1 when the plugin failed."""
    kept = replace(done, held_back=switch.held_back)
    result = {**kept.as_json(), "ok": switch.ok, "plugin": switch.plugin}
    lines = kept.lines()
    if switch.ok:
        lines.append(switch.message)
    else:
        result["error"] = switch.message
        sys.stderr.write(f"oo-ratchet: error: {switch.message}\n")
    printed = [json.dumps(result)] if call.output.json else lines
    return call.output.report(printed, int(not switch.ok), native=True)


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
    "Turn oo-ratchet on in this git repository: deposit the agent guide, write "
    "the enabled marker, import the guide, add the permission rules and turn the "
    "Claude Code plugin on. --scope local (the default) uses "
    ".punt-labs/local/oo-ratchet/, CLAUDE.local.md and .claude/settings.local.json; "
    "--scope project uses .punt-labs/oo-ratchet/, CLAUDE.md and "
    ".claude/settings.json. Commits nothing; exit 2 when it cannot, 1 when claude "
    "fails.",
    (SCOPE, REFRESH, CLEAR_OPT_OUT),
    _enable,
    sourced=False,
)
DISABLE = Verb(
    "",
    "Turn oo-ratchet off in this git repository: remove the scope's import line, "
    "enabled marker and the permission rules enable added, and turn the plugin off. "
    "The guide, baselines and audit files stay. Commits nothing; exit 2 when it "
    "cannot, 1 when claude fails.",
    (SCOPE, OPT_OUT),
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
