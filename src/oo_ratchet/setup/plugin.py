"""Register or remove the Claude Code plugin through ``claude plugin`` commands.

Every program runs through the ``Shell`` port, so a test scripts ``claude``.
A ``claude`` command that fails is a failure, reported with its own
message; it is never read as a reason to skip the plugin. The plugin is the
user-scope install of ``oo-ratchet@punt-labs``, read from ``claude plugin list
--json``; a project-scope or local-scope entry is not it.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, Self, cast

from oo_ratchet.core.domain.parsed import is_table

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

_logger = logging.getLogger(__name__)

_PLUGIN = "oo-ratchet@punt-labs"
_SCOPE = "user"
_MARKETPLACE = "punt-labs"
_MARKETPLACE_REPO = "punt-labs/claude-plugins"
_MARKETPLACE_URL = f"https://github.com/{_MARKETPLACE_REPO}.git"
"""The source a new registration gets: it clones with no SSH key."""
_SOURCE_FIELDS = {"github": "repo", "git": "url"}
"""The entry field naming the repository, for the source types that can be ours."""
_GITHUB_HOSTS = ("github.com/", "github.com:")
_SWITCH = "OO_RATCHET_NO_PLUGIN"
"""The environment variable that skips the plugin when it is exactly ``1``."""

_COMMAND_TIMEOUT = 600.0
"""Seconds one ``claude plugin`` command may take: a clone over a slow link."""
_HELD_LOCALLY = "is installed at local scope, not project"
"""claude's refusal to write a project entry over one in settings.local.json."""
_LATER = "Add it later with: oo-ratchet install"
_REMOVE_CLI = "Remove the CLI with: uv tool uninstall punt-oo-ratchet"


@dataclass(frozen=True, slots=True)
class Ran:
    """One finished program: its exit code and output."""

    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        """Return whether the program exited 0."""
        return self.code == 0

    def text(self) -> str:
        """Return what the program printed, stderr then stdout."""
        printed = [part for part in (self.err.strip(), self.out.strip()) if part]
        return "\n".join(printed) or f"exit {self.code}"


class Shell(Protocol):
    """The programs and environment the plugin commands use."""

    def found(self, name: str) -> bool:
        """Return whether the program ``name`` is on PATH."""
        ...

    def setting(self, name: str) -> str | None:
        """Return the environment variable ``name``, ``None`` when unset."""
        ...

    def run(self, args: Sequence[str], timeout: float) -> Ran:
        """Run ``args`` with no stdin; give up after ``timeout`` seconds."""
        ...


@dataclass(frozen=True, slots=True)
class Outcome:
    """What an install or uninstall did: ``plugin`` names the result."""

    ok: bool
    plugin: str
    message: str
    held_back: str = ""
    """A settings file to keep out of the commit: it says the opposite."""

    def as_json(self) -> dict[str, object]:
        """Return the one JSON object: the result, or ``{"error": ...}``."""
        if not self.ok:
            return {"error": self.message}
        return {"ok": True, "plugin": self.plugin, "message": self.message}


class _StepError(Exception):
    """A ``claude`` command failed; the message names it and its output."""


class _ReversedError(_StepError):
    """The settings file was left saying the opposite of what was asked."""


def _source(entry: Mapping[str, object]) -> str:
    """Describe where a marketplace entry comes from, for a message."""
    kind = entry.get("source", "unknown")
    for key in ("repo", "url", "path"):
        value = entry.get(key)
        if isinstance(value, str) and value:
            return f"{value} ({kind} source)"
    return f"an unnamed {kind} source"


class _Claude:
    """Run ``claude plugin`` commands, failing loudly."""

    _shell: Shell

    def __new__(cls, shell: Shell) -> Self:
        """Run through ``shell``."""
        self = super().__new__(cls)
        self._shell = shell
        return self

    def plugin(self, *args: str) -> str:
        """Run ``claude plugin ARGS`` and return stdout; raise when it fails."""
        command = ("claude", "plugin", *args)
        ran = self._shell.run(command, _COMMAND_TIMEOUT)
        if not ran.ok:
            msg = f"{' '.join(command)} failed: {ran.text()}"
            raise _StepError(msg)
        return ran.out


def _installed(claude: _Claude) -> bool:
    """Return whether the plugin is installed at user scope, enabled or not."""
    return any(
        entry.get("id") == _PLUGIN and entry.get("scope") == _SCOPE
        for entry in _entries(claude, "list", "--json")
    )


def _marketplace(claude: _Claude) -> dict[str, object] | None:
    """Return the entry of the marketplace named punt-labs; None when absent."""
    for entry in _entries(claude, "marketplace", "list", "--json"):
        if entry.get("name") == _MARKETPLACE:
            return entry
    return None


def _repository(location: str) -> str:
    """Return ``owner/repo`` in lower case, whatever the scheme of ``location``."""
    address = location.lower().rstrip("/").removesuffix(".git")
    name = address.rpartition("://")[2].removeprefix("git@")
    for host in _GITHUB_HOSTS:
        name = name.removeprefix(host)
    return name


def _ours(entry: Mapping[str, object]) -> bool:
    """Return whether a marketplace entry is our GitHub repository."""
    field = _SOURCE_FIELDS.get(str(entry.get("source")))
    value = entry.get(field) if field else None
    return isinstance(value, str) and _repository(value) == _MARKETPLACE_REPO


def _entries(claude: _Claude, *args: str) -> list[dict[str, object]]:
    """Return the JSON list ``claude plugin ARGS`` prints; raise when it is not."""
    out = claude.plugin(*args)
    try:
        data: object = json.loads(out)
    except ValueError as exc:  # JSONDecodeError, or an integer past the digit limit
        msg = f"claude plugin {' '.join(args)} printed no JSON ({exc}): {out!r}"
        raise _StepError(msg) from exc
    if not isinstance(data, list):
        msg = f"claude plugin {' '.join(args)} printed JSON that is not a list"
        raise _StepError(msg)
    rows = cast("list[object]", data)
    if not all(isinstance(row, dict) for row in rows):
        msg = f"claude plugin {' '.join(args)} printed a JSON list holding a non-object"
        raise _StepError(msg)
    return [cast("dict[str, object]", row) for row in rows]


class PluginInstall:
    """Register the marketplace and (re)install the plugin at user scope."""

    _shell: Shell
    _no_plugin: bool

    def __new__(cls, shell: Shell, *, no_plugin: bool) -> Self:
        """Install through ``shell``; ``no_plugin`` skips the plugin."""
        self = super().__new__(cls)
        self._shell = shell
        self._no_plugin = no_plugin
        return self

    def run(self) -> Outcome:
        """Install the plugin, or say why it was skipped; a failure is not ok."""
        reason = self._skip_reason()
        if reason:
            return Outcome(ok=True, plugin="skipped", message=self.skipped(reason))
        try:
            _PluginSteps(_Claude(self._shell)).run()
        except _StepError as exc:
            return Outcome(ok=False, plugin="failed", message=str(exc))
        return Outcome(
            ok=True,
            plugin="installed",
            message=f"Claude Code plugin {_PLUGIN} installed at user scope",
        )

    @staticmethod
    def skipped(reason: str) -> str:
        """Return the message of a skipped plugin: the CLI works without it."""
        return f"CLI installed; plugin skipped ({reason}). {_LATER}"

    def _skip_reason(self) -> str:
        if self._no_plugin:
            return "--no-plugin"
        if self._switch_on():
            return f"{_SWITCH}=1"
        missing = [p for p in ("claude", "git") if not self._shell.found(p)]
        return f"{missing[0]} not found" if missing else ""

    def _switch_on(self) -> bool:
        """Return whether the switch is exactly ``1``; warn on any other value."""
        value = self._shell.setting(_SWITCH)
        if value and value != "1":
            _logger.warning(
                "%s is %r; only 1 skips the plugin, so it is installed",
                _SWITCH,
                value,
            )
        return value == "1"


class _PluginSteps:
    """The ``claude plugin`` commands of one install, in order."""

    _claude: _Claude

    def __new__(cls, claude: _Claude) -> Self:
        """Run the steps through ``claude``."""
        self = super().__new__(cls)
        self._claude = claude
        return self

    def run(self) -> None:
        """Read the plugins, register the marketplace, reinstall, and verify.

        The plugin listing is read and checked before anything changes, so a
        listing that fails or is malformed leaves the marketplace as it was.
        """
        installed = _installed(self._claude)
        self._register()
        if installed:
            self._claude.plugin("uninstall", _PLUGIN, "--scope", _SCOPE)
        self._claude.plugin("install", _PLUGIN, "--scope", _SCOPE)
        if not _installed(self._claude):
            msg = (
                f"{_PLUGIN} installed but not listed at {_SCOPE} scope by "
                "claude plugin list --json"
            )
            raise _StepError(msg)

    def _register(self) -> None:
        """Add the marketplace by its HTTPS URL, or update the registered one.

        A registration keeps its source: Claude Code refuses ``add`` over
        another source, and switching would mean removing the marketplace and
        its plugins. A marketplace of that name from elsewhere is refused.
        """
        entry = _marketplace(self._claude)
        if entry is None:
            self._claude.plugin("marketplace", "add", _MARKETPLACE_URL)
            return
        if not _ours(entry):
            msg = (
                f"a marketplace named {_MARKETPLACE} is registered from "
                f"{_source(entry)}, "
                f"not {_MARKETPLACE_REPO}; it is left as it is. Remove it with "
                f"claude plugin marketplace remove {_MARKETPLACE}, then run "
                "oo-ratchet install again"
            )
            raise _StepError(msg)
        self._update()

    def _update(self) -> None:
        """Update the registered marketplace; a failure says what to do next."""
        try:
            self._claude.plugin("marketplace", "update", _MARKETPLACE)
        except _StepError as exc:
            msg = (
                f"{exc}\nRun claude plugin marketplace update {_MARKETPLACE} to see "
                "the cause; if the registration uses an SSH address that no longer "
                "works, that is the likely cause."
            )
            raise _StepError(msg) from exc


class PluginSwitch:
    """Turn the installed plugin on or off in one repository scope.

    ``shell`` runs in the repository's root, where ``claude`` finds the scope's
    ``settings`` file. ``plugin`` in the result is ``on``, ``off``, ``skipped``
    (no ``claude``, or the plugin is not installed: not a failure) or ``failed``.
    ``claude`` alone writes the settings file's ``enabledPlugins``.
    """

    _shell: Shell
    _scope: str
    _settings: Path

    def __new__(cls, shell: Shell, scope: str, settings: Path) -> Self:
        """Switch at ``scope``, ``local`` or ``project``, through ``shell``."""
        self = super().__new__(cls)
        self._shell = shell
        self._scope = scope
        self._settings = settings
        return self

    def turn(self, *, on: bool) -> Outcome:
        """Run ``claude plugin enable`` or ``disable`` at the scope."""
        verb, state = ("enable", "on") if on else ("disable", "off")
        command = f"claude plugin {verb} {_PLUGIN} --scope {self._scope}"
        if not self._shell.found("claude"):
            return self._skipped(state, f"claude not found; run: {command}")
        claude = _Claude(self._shell)
        try:
            listed = _entries(claude, "list", "--json")
            if all(entry.get("id") != _PLUGIN for entry in listed):
                why = f"not installed; run: oo-ratchet install, then {command}"
                return self._skipped(state, why)
            self._recorded(claude, on=on)
        except _ReversedError as exc:
            return self._failed(str(exc), held_back=self._file)
        except _StepError as exc:
            why = self._held_locally(verb) if _HELD_LOCALLY in str(exc) else str(exc)
            return self._failed(why)
        message = f"Claude Code plugin {_PLUGIN} is {state} ({self._scope} scope)."
        return Outcome(ok=True, plugin=state, message=message)

    def _recorded(self, claude: _Claude, *, on: bool) -> None:
        """Have the scope's settings file say ``on``.

        ``claude`` answers "already" from every scope together and then writes
        nothing, so a clone would not get the choice: switching the other way
        and back writes it.
        """
        verb, other = ("enable", "disable") if on else ("disable", "enable")
        if not self._already(claude, verb) or self._says(on=on):
            return
        self._already(claude, other)
        self._switch_back(claude, on=on)

    def _switch_back(self, claude: _Claude, *, on: bool) -> None:
        """Write the choice over its opposite, trying a failed call once more."""
        verb, now = ("enable", "off") if on else ("disable", "on")
        why = (
            f"claude says {_PLUGIN} is already {verb}d at {self._scope} scope, "
            f"but {self._settings} has no entry saying so"
        )
        for _ in range(2):
            try:
                self._already(claude, verb)
                break
            except _StepError as exc:
                _logger.info("Switching back failed", exc_info=True)
                why = str(exc)
        if self._says(on=on):
            return
        if not self._says(on=not on):
            raise _StepError(why)
        whom = "everyone" if self._scope == "project" else "this checkout"
        msg = (
            f"{why}\n{self._file} now turns the plugin {now} for {whom}; run "
            f"oo-ratchet {verb} --scope {self._scope} again"
        )
        raise _ReversedError(msg)

    def _held_locally(self, verb: str) -> str:
        """Say what is in place, why the project entry is not, and the way out."""
        done = (
            "The guide, marker and permission rules are in place"
            if verb == "enable"
            else "The import line, marker and recorded rules are removed"
        )
        return (
            f"{done}, but the project's plugin entry was not written because your "
            f"own .claude/settings.local.json holds one. Remove {_PLUGIN} from "
            "enabledPlugins in that file, then run the same command again."
        )

    @property
    def _file(self) -> str:
        """Return the settings file as the repository names it."""
        return f".claude/{self._settings.name}"

    @staticmethod
    def _failed(why: str, held_back: str = "") -> Outcome:
        return Outcome(ok=False, plugin="failed", message=why, held_back=held_back)

    def _already(self, claude: _Claude, verb: str) -> bool:
        """Run ``claude plugin VERB``; return whether it answered "already"."""
        try:
            claude.plugin(verb, _PLUGIN, "--scope", self._scope)
        except _StepError as exc:
            if f"is already {verb}d at" not in str(exc):
                raise
            return True
        return False

    def _says(self, *, on: bool) -> bool:
        """Return whether the settings file records the plugin as ``on``."""
        try:
            held: object = json.loads(self._settings.read_bytes())
        except (OSError, ValueError):
            return False
        if not is_table(held):
            return False
        plugins = held.get("enabledPlugins")
        return is_table(plugins) and plugins.get(_PLUGIN) is on

    @staticmethod
    def _skipped(state: str, why: str) -> Outcome:
        message = f"Claude Code plugin not turned {state}: {why}"
        return Outcome(ok=True, plugin="skipped", message=message)


def plugin_state(shell: Shell, root: Path) -> Outcome:
    """Say whether the plugin is on in the repository at ``root``.

    ``shell`` runs there. Off is not a failure, and another project's install
    does not count.
    """
    command = f"claude plugin enable {_PLUGIN} --scope local"
    if not shell.found("claude"):
        message = f"claude not found, so {_PLUGIN} is not loaded"
        return Outcome(ok=True, plugin="skipped", message=message)
    try:
        listed = _entries(_Claude(shell), "list", "--json")
    except _StepError as exc:
        return Outcome(ok=False, plugin="failed", message=str(exc))
    ours = [
        entry
        for entry in listed
        if entry.get("id") == _PLUGIN and _applies(entry, root)
    ]
    if not ours:
        message = f"{_PLUGIN} is not installed; run: oo-ratchet install"
        return Outcome(ok=True, plugin="skipped", message=message)
    if any(entry.get("enabled") is True for entry in ours):
        message = f"{_PLUGIN} is on in this repository"
        return Outcome(ok=True, plugin="on", message=message)
    message = f"{_PLUGIN} is off in this repository; run: {command}"
    return Outcome(ok=True, plugin="off", message=message)


def _applies(entry: Mapping[str, object], root: Path) -> bool:
    """Return whether a listed install is for every project or the one at ``root``."""
    project = entry.get("projectPath")
    if not isinstance(project, str):
        return True
    return Path(project).resolve() == root.resolve()


def uninstall_plugin(shell: Shell) -> Outcome:
    """Remove the plugin through ``shell`` when it is installed; absence is success.

    A failed ``claude`` command is not ok.
    """
    if not shell.found("claude"):
        return Outcome(
            ok=True,
            plugin="absent",
            message=f"claude not found; no plugin. {_REMOVE_CLI}",
        )
    claude = _Claude(shell)
    try:
        installed = _installed(claude)
        if installed:
            claude.plugin("uninstall", _PLUGIN, "--scope", _SCOPE)
    except _StepError as exc:
        return Outcome(ok=False, plugin="failed", message=str(exc))
    return _retired(claude, installed=installed)


def _retired(claude: _Claude, *, installed: bool) -> Outcome:
    """Retire the marketplace after the plugin step, on every run.

    A rerun after a failed marketplace step finds the plugin absent and
    retries the step here.
    """
    try:
        market = _retire_marketplace(claude)
    except _StepError as exc:
        gone = "was uninstalled" if installed else "is not installed"
        return Outcome(
            ok=False,
            plugin="failed",
            message=(
                f"{_PLUGIN} {gone}, but the marketplace step failed: {exc}; "
                "run oo-ratchet uninstall again"
            ),
        )
    done = "uninstalled" if installed else f"not installed at {_SCOPE} scope"
    return Outcome(
        ok=True,
        plugin="uninstalled" if installed else "absent",
        message=f"{_PLUGIN} {done}; {market}. {_REMOVE_CLI}",
    )


def _retire_marketplace(claude: _Claude) -> str:
    """Remove our marketplace once no punt-labs plugin is left; say what happened.

    Every plugin of every scope counts, so a project-scope punt-labs plugin
    keeps the marketplace. A ``punt-labs`` marketplace from another source is
    not ours and is left as it is.
    """
    left = sorted(
        str(entry.get("id"))
        for entry in _entries(claude, "list", "--json")
        if str(entry.get("id", "")).endswith(f"@{_MARKETPLACE}")
    )
    if left:
        return f"marketplace {_MARKETPLACE} kept for {', '.join(left)}"
    entry = _marketplace(claude)
    if entry is None:
        return f"marketplace {_MARKETPLACE} not registered"
    if not _ours(entry):
        return (
            f"marketplace {_MARKETPLACE} from {_source(entry)} is not ours; "
            "left as it is"
        )
    claude.plugin("marketplace", "remove", _MARKETPLACE)
    return f"marketplace {_MARKETPLACE} removed"
