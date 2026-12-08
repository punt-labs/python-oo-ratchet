"""`oo-ratchet install` and `uninstall` against a scripted shell: no real claude."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Self

from oo_ratchet.setup.plugin import PluginInstall, PluginUninstall, Ran

PLUGIN = "oo-ratchet@punt-labs"
REWRITE = {
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "url.https://github.com/.insteadOf",
    "GIT_CONFIG_VALUE_0": "git@github.com:",
}


class FakeShell:
    """A shell whose programs answer from a script and log every call."""

    _found: set[str]
    _answers: dict[str, Ran]
    _settings: dict[str, str]
    _calls: list[tuple[str, dict[str, str]]]

    def __new__(
        cls,
        found: Sequence[str] = ("claude", "git", "ssh"),
        answers: Mapping[str, Ran] | None = None,
        settings: Mapping[str, str] | None = None,
    ) -> Self:
        """Find ``found``; answer each joined command line from ``answers``."""
        self = super().__new__(cls)
        self._found = set(found)
        self._answers = dict(answers or {})
        self._settings = dict(settings or {})
        self._calls = []
        return self

    def found(self, name: str) -> bool:
        """Return whether ``name`` is on the fake PATH."""
        return name in self._found

    def setting(self, name: str) -> str | None:
        """Return the fake environment's ``name``."""
        return self._settings.get(name)

    def run(self, args: Sequence[str], env: Mapping[str, str]) -> Ran:
        """Log the call and return its scripted answer (exit 0, no output)."""
        line = " ".join(args)
        self._calls.append((line, dict(env)))
        for prefix, answer in self._answers.items():
            if line.startswith(prefix):
                return answer
        return Ran(0, "", "")

    def lines(self) -> list[str]:
        """Return each logged command line."""
        return [line for line, _ in self._calls]

    def env_of(self, prefix: str) -> dict[str, str]:
        """Return the environment of the first call starting with ``prefix``."""
        return next(env for line, env in self._calls if line.startswith(prefix))


LISTED = Ran(0, f"  {PLUGIN}\n", "")
SSH_OK = Ran(1, "", "Hi you! You've successfully authenticated, but no shell.")
MARKET = Ran(0, "punt-labs (punt-labs/claude-plugins)\n", "")


def _install(shell: FakeShell, *, no_plugin: bool = False) -> tuple[bool, str]:
    outcome = PluginInstall(shell, no_plugin=no_plugin).run()
    return outcome.ok, outcome.message


def test_no_plugin_flag_skips_every_plugin_command() -> None:
    shell = FakeShell()
    ok, message = _install(shell, no_plugin=True)
    assert ok
    assert message.startswith("CLI installed; plugin skipped (--no-plugin)")
    assert "claude plugin install oo-ratchet@punt-labs" in message
    assert shell.lines() == []


def test_the_environment_switch_skips_only_when_exactly_one() -> None:
    skipped = FakeShell(settings={"OO_RATCHET_NO_PLUGIN": "1"})
    assert "OO_RATCHET_NO_PLUGIN=1" in _install(skipped)[1]
    assert skipped.lines() == []
    other = FakeShell(
        settings={"OO_RATCHET_NO_PLUGIN": "yes"},
        answers={"claude plugin list": LISTED},
    )
    assert _install(other)[0]
    assert f"claude plugin install {PLUGIN} --scope user" in other.lines()


def test_a_missing_claude_or_git_skips_with_the_reason() -> None:
    no_claude = FakeShell(found=("git",))
    assert "plugin skipped (claude not found)" in _install(no_claude)[1]
    no_git = FakeShell(found=("claude",))
    assert "plugin skipped (git not found)" in _install(no_git)[1]
    assert no_claude.lines() == no_git.lines() == []


def test_a_fresh_machine_adds_the_marketplace_and_installs() -> None:
    shell = FakeShell(answers={"ssh": SSH_OK, "claude plugin list": LISTED})
    ok, _ = _install(shell)
    assert ok
    claude = [line for line in shell.lines() if line.startswith("claude")]
    assert claude == [
        "claude plugin marketplace list",
        "claude plugin marketplace add punt-labs/claude-plugins",
        "claude plugin list",
        f"claude plugin uninstall {PLUGIN}",
        f"claude plugin install {PLUGIN} --scope user",
        "claude plugin list",
    ]


def test_a_registered_marketplace_is_updated_not_added() -> None:
    shell = FakeShell(
        answers={"claude plugin marketplace list": MARKET, "claude plugin list": LISTED}
    )
    assert _install(shell)[0]
    assert "claude plugin marketplace update punt-labs" in shell.lines()
    assert not any("marketplace add" in line for line in shell.lines())


def test_an_absent_plugin_is_not_uninstalled_first() -> None:
    lists = iter([Ran(0, "", ""), LISTED])

    class Listing(FakeShell):
        def run(self, args: Sequence[str], env: Mapping[str, str]) -> Ran:
            answer = super().run(args, env)
            return next(lists) if list(args) == ["claude", "plugin", "list"] else answer

    shell = Listing()
    assert _install(shell)[0]
    assert not any("uninstall" in line for line in shell.lines())


def test_a_failed_uninstall_of_the_old_plugin_fails_the_install() -> None:
    shell = FakeShell(
        answers={
            "claude plugin list": LISTED,
            "claude plugin uninstall": Ran(1, "", "policy forbids removal"),
        }
    )
    ok, message = _install(shell)
    assert not ok
    assert "policy forbids removal" in message
    assert not any(line.startswith("claude plugin install") for line in shell.lines())


def test_a_failed_plugin_install_fails_and_is_not_skipped() -> None:
    shell = FakeShell(
        answers={
            "claude plugin list": LISTED,
            "claude plugin install": Ran(1, "", "blocked by managed settings"),
        }
    )
    ok, message = _install(shell)
    assert not ok
    assert "blocked by managed settings" in message
    assert "skipped" not in message


def test_a_plugin_missing_after_install_fails() -> None:
    shell = FakeShell()
    ok, message = _install(shell)
    assert not ok
    assert "not listed" in message


def test_without_ssh_the_rewrite_goes_to_claude_through_the_environment() -> None:
    shell = FakeShell(answers={"claude plugin list": LISTED})
    assert _install(shell)[0]
    probe = next(line for line in shell.lines() if line.startswith("ssh"))
    assert "StrictHostKeyChecking=yes" in probe
    assert "BatchMode=yes" in probe
    for line in shell.lines():
        if line.startswith("claude"):
            assert REWRITE.items() <= shell.env_of(line).items()
    assert not any(line.startswith("git config") for line in shell.lines())


def test_with_ssh_no_rewrite_is_passed() -> None:
    shell = FakeShell(answers={"ssh": SSH_OK, "claude plugin list": LISTED})
    assert _install(shell)[0]
    assert "GIT_CONFIG_COUNT" not in shell.env_of("claude plugin install")


def test_uninstall_removes_an_installed_plugin() -> None:
    shell = FakeShell(answers={"claude plugin list": LISTED})
    outcome = PluginUninstall(shell).run()
    assert outcome.ok
    assert f"claude plugin uninstall {PLUGIN}" in shell.lines()
    assert "uv tool uninstall punt-oo-ratchet" in outcome.message


def test_uninstall_of_an_absent_plugin_succeeds() -> None:
    shell = FakeShell()
    outcome = PluginUninstall(shell).run()
    assert outcome.ok
    assert "not installed" in outcome.message
    assert not any("uninstall" in line for line in shell.lines())


def test_uninstall_without_claude_succeeds_with_a_note() -> None:
    outcome = PluginUninstall(FakeShell(found=())).run()
    assert outcome.ok
    assert "claude not found" in outcome.message


def test_a_failed_uninstall_fails() -> None:
    shell = FakeShell(
        answers={
            "claude plugin list": LISTED,
            "claude plugin uninstall": Ran(1, "", "cannot remove"),
        }
    )
    outcome = PluginUninstall(shell).run()
    assert not outcome.ok
    assert "cannot remove" in outcome.message
