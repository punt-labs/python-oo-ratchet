"""Register or remove the Claude Code plugin through ``claude plugin`` commands.

Every program runs through the ``Shell`` port, so a test scripts ``claude`` and
``ssh``. A ``claude`` command that fails is a failure, reported with its own
message; it is never read as a reason to skip the plugin.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

PLUGIN = "oo-ratchet@punt-labs"
MARKETPLACE = "punt-labs"
MARKETPLACE_REPO = "punt-labs/claude-plugins"
SWITCH = "OO_RATCHET_NO_PLUGIN"
"""The environment variable that skips the plugin when it is exactly ``1``."""

HTTPS_REWRITE = {
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "url.https://github.com/.insteadOf",
    "GIT_CONFIG_VALUE_0": "git@github.com:",
}
"""git reads this from the environment of the one process: no global config."""

SSH_PROBE = (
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
LATER = (
    f"Add it later: claude plugin marketplace add {MARKETPLACE_REPO} && "
    f"claude plugin install {PLUGIN} --scope user"
)
REMOVE_CLI = "Remove the CLI with: uv tool uninstall punt-oo-ratchet"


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
        """Return what the program printed, stderr first."""
        return (self.err.strip() or self.out.strip()) or f"exit {self.code}"


class Shell(Protocol):
    """The programs and environment the plugin commands use."""

    def found(self, name: str) -> bool:
        """Return whether the program ``name`` is on PATH."""
        ...

    def setting(self, name: str) -> str | None:
        """Return the environment variable ``name``, ``None`` when unset."""
        ...

    def run(self, args: Sequence[str], env: Mapping[str, str]) -> Ran:
        """Run ``args`` with no stdin, ``env`` added to the environment."""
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


class _Claude:
    """Run ``claude plugin`` commands with one environment, failing loudly."""

    _shell: Shell
    _env: Mapping[str, str]

    def __new__(cls, shell: Shell, env: Mapping[str, str]) -> Self:
        """Run through ``shell`` with ``env`` added."""
        self = super().__new__(cls)
        self._shell = shell
        self._env = env
        return self

    def plugin(self, *args: str) -> str:
        """Run ``claude plugin ARGS`` and return stdout; raise when it fails."""
        command = ("claude", "plugin", *args)
        ran = self._shell.run(command, self._env)
        if not ran.ok:
            msg = f"{' '.join(command)} failed: {ran.text()}"
            raise _StepError(msg)
        return ran.out

    def installed(self) -> bool:
        """Return whether ``claude plugin list`` names the plugin."""
        return PLUGIN in self.plugin("list")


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
        claude = _Claude(self._shell, self._git_env())
        try:
            self._install(claude)
        except _StepError as exc:
            return Outcome(ok=False, plugin="failed", message=str(exc))
        return Outcome(
            ok=True,
            plugin="installed",
            message=f"Claude Code plugin {PLUGIN} installed",
        )

    @staticmethod
    def skipped(reason: str) -> str:
        """Return the message of a skipped plugin: the CLI works without it."""
        return f"CLI installed; plugin skipped ({reason}). {LATER}"

    def _skip_reason(self) -> str:
        if self._no_plugin:
            return "--no-plugin"
        if self._shell.setting(SWITCH) == "1":
            return f"{SWITCH}=1"
        missing = [p for p in ("claude", "git") if not self._shell.found(p)]
        return f"{missing[0]} not found" if missing else ""

    def _git_env(self) -> Mapping[str, str]:
        """Return the HTTPS rewrite when SSH to GitHub does not authenticate."""
        if self._shell.found("ssh"):
            ran = self._shell.run(SSH_PROBE, {})
            if "successfully authenticated" in ran.out + ran.err:
                return {}
        return HTTPS_REWRITE

    @staticmethod
    def _install(claude: _Claude) -> None:
        if MARKETPLACE in claude.plugin("marketplace", "list"):
            claude.plugin("marketplace", "update", MARKETPLACE)
        else:
            claude.plugin("marketplace", "add", MARKETPLACE_REPO)
        if claude.installed():
            claude.plugin("uninstall", PLUGIN)
        claude.plugin("install", PLUGIN, "--scope", "user")
        if not claude.installed():
            msg = f"{PLUGIN} installed but not listed by claude plugin list"
            raise _StepError(msg)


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
                message=f"claude not found; no plugin. {REMOVE_CLI}",
            )
        claude = _Claude(self._shell, {})
        try:
            removed = self._remove(claude)
        except _StepError as exc:
            return Outcome(ok=False, plugin="failed", message=str(exc))
        if not removed:
            return Outcome(
                ok=True,
                plugin="absent",
                message=f"{PLUGIN} not installed. {REMOVE_CLI}",
            )
        return Outcome(
            ok=True, plugin="uninstalled", message=f"{PLUGIN} uninstalled. {REMOVE_CLI}"
        )

    @staticmethod
    def _remove(claude: _Claude) -> bool:
        if not claude.installed():
            return False
        claude.plugin("uninstall", PLUGIN)
        return True
