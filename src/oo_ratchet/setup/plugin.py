"""Register or remove the Claude Code plugin through ``claude plugin`` commands.

Every program runs through the ``Shell`` port, so a test scripts ``claude`` and
``ssh``. A ``claude`` command that fails is a failure, reported with its own
message; it is never read as a reason to skip the plugin. The plugin is the
user-scope install of ``oo-ratchet@punt-labs``, read from ``claude plugin list
--json``; a project-scope or local-scope entry is not it.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self, cast

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

_logger = logging.getLogger(__name__)

_PLUGIN = "oo-ratchet@punt-labs"
_SCOPE = "user"
_MARKETPLACE = "punt-labs"
_MARKETPLACE_REPO = "punt-labs/claude-plugins"
_MARKETPLACE_SOURCES = frozenset(
    {
        _MARKETPLACE_REPO,
        f"https://github.com/{_MARKETPLACE_REPO}",
        f"git@github.com:{_MARKETPLACE_REPO}",
    }
)
"""The sources, ``.git`` removed, that name the punt-labs catalog."""
_SWITCH = "OO_RATCHET_NO_PLUGIN"
"""The environment variable that skips the plugin when it is exactly ``1``."""

_GIT_INT_MAX = 2**31 - 1
"""git keeps GIT_CONFIG_COUNT in a C int."""
_NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0"}
"""git fails rather than asks for a password, even on /dev/tty."""
_REWRITE_KEY = "url.https://github.com/.insteadOf"
_REWRITE_VALUE = "git@github.com:"

_COMMAND_TIMEOUT = 600.0
"""Seconds one ``claude plugin`` command may take: a clone over a slow link."""
_SSH_TIMEOUT = 15.0
"""Seconds the SSH probe may take; a probe that runs out means no SSH."""
_SSH_PROBE = (
    "ssh",
    "-n",
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=5",
    "-T",
    "git@github.com",
)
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

    def run(self, args: Sequence[str], env: Mapping[str, str], timeout: float) -> Ran:
        """Run ``args`` with no stdin and ``env`` added; give up after ``timeout``."""
        ...


@dataclass(frozen=True, slots=True)
class Outcome:
    """What an install or uninstall did: ``plugin`` names the result."""

    ok: bool
    plugin: str
    message: str

    def as_json(self) -> dict[str, object]:
        """Return the one JSON object: the result, or ``{"error": ...}``."""
        if not self.ok:
            return {"error": self.message}
        return {"ok": True, "plugin": self.plugin, "message": self.message}


class _StepError(Exception):
    """A ``claude`` command failed; the message names it and its output."""


def _source(entry: Mapping[str, object]) -> str:
    """Return where a marketplace entry comes from: its repo, url or path."""
    for key in ("repo", "url", "path"):
        value = entry.get(key)
        if isinstance(value, str) and value:
            return value
    return f"an unnamed {entry.get('source', 'unknown')} source"


class _Claude:
    """Run ``claude plugin`` commands with one environment, failing loudly."""

    _shell: Shell
    _env: Mapping[str, str]

    def __new__(cls, shell: Shell, env: Mapping[str, str]) -> Self:
        """Run through ``shell`` with ``env`` and no git prompt added."""
        self = super().__new__(cls)
        self._shell = shell
        self._env = {**env, **_NO_PROMPT}
        return self

    def plugin(self, *args: str) -> str:
        """Run ``claude plugin ARGS`` and return stdout; raise when it fails."""
        command = ("claude", "plugin", *args)
        ran = self._shell.run(command, self._env, _COMMAND_TIMEOUT)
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


def _marketplace(claude: _Claude) -> str | None:
    """Return the source of the marketplace named punt-labs; None when absent."""
    for entry in _entries(claude, "marketplace", "list", "--json"):
        if entry.get("name") == _MARKETPLACE:
            return _source(entry)
    return None


def _ours(source: str) -> bool:
    """Return whether a marketplace source names the punt-labs catalog."""
    return source.removesuffix(".git") in _MARKETPLACE_SOURCES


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
            _PluginSteps(_Claude(self._shell, self._git_env())).run()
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

    def _git_env(self) -> Mapping[str, str]:
        """Return the HTTPS rewrite when SSH to GitHub does not authenticate."""
        if self._ssh_works():
            return {}
        rewrite = self._rewrite()
        _logger.warning("SSH auth to GitHub unavailable, using HTTPS fallback")
        return rewrite

    def _ssh_works(self) -> bool:
        if not self._shell.found("ssh"):
            return False
        ran = self._shell.run(_SSH_PROBE, _NO_PROMPT, _SSH_TIMEOUT)
        return "successfully authenticated" in ran.out + ran.err

    def _rewrite(self) -> Mapping[str, str]:
        """Return the rewrite as the entry after the caller's own git entries."""
        count = self._shell.setting("GIT_CONFIG_COUNT") or "0"
        # str.isdigit() passes "²" and "٣"; git and int() take ASCII digits only.
        if not (count.isascii() and count.isdigit()):
            msg = f"GIT_CONFIG_COUNT is {count!r}, not a count; git refuses it"
            raise _StepError(msg)
        # git reads the count as a C int; the rewrite needs one more entry.
        if len(count) > len(str(_GIT_INT_MAX)) or int(count) >= _GIT_INT_MAX:
            msg = f"GIT_CONFIG_COUNT has {len(count)} digits; git cannot add an entry"
            raise _StepError(msg)
        index = int(count)
        return {
            "GIT_CONFIG_COUNT": str(index + 1),
            f"GIT_CONFIG_KEY_{index}": _REWRITE_KEY,
            f"GIT_CONFIG_VALUE_{index}": _REWRITE_VALUE,
        }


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
        """Add or update the marketplace; refuse one of that name from elsewhere."""
        source = _marketplace(self._claude)
        if source is None:
            self._claude.plugin("marketplace", "add", _MARKETPLACE_REPO)
            return
        if not _ours(source):
            msg = (
                f"a marketplace named {_MARKETPLACE} is registered from {source}, "
                f"not {_MARKETPLACE_REPO}; it is left as it is. Remove it with "
                f"claude plugin marketplace remove {_MARKETPLACE}, then run "
                "oo-ratchet install again"
            )
            raise _StepError(msg)
        self._claude.plugin("marketplace", "update", _MARKETPLACE)


class PluginUninstall:
    """Remove the plugin when it is installed; absence is success."""

    _shell: Shell

    def __new__(cls, shell: Shell) -> Self:
        """Uninstall through ``shell``."""
        self = super().__new__(cls)
        self._shell = shell
        return self

    def run(self) -> Outcome:
        """Remove the plugin; a failed ``claude`` command is not ok."""
        if not self._shell.found("claude"):
            return Outcome(
                ok=True,
                plugin="absent",
                message=f"claude not found; no plugin. {_REMOVE_CLI}",
            )
        claude = _Claude(self._shell, {})
        try:
            installed = _installed(claude)
            if installed:
                claude.plugin("uninstall", _PLUGIN, "--scope", _SCOPE)
        except _StepError as exc:
            return Outcome(ok=False, plugin="failed", message=str(exc))
        return self._retired(claude, installed=installed)

    @staticmethod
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
    source = _marketplace(claude)
    if source is None:
        return f"marketplace {_MARKETPLACE} not registered"
    if not _ours(source):
        return f"marketplace {_MARKETPLACE} from {source} is not ours; left as it is"
    claude.plugin("marketplace", "remove", _MARKETPLACE)
    return f"marketplace {_MARKETPLACE} removed"
