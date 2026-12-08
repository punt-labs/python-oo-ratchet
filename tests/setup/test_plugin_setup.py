"""`oo-ratchet install` and `uninstall` against a scripted shell: no real claude."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Self

from oo_ratchet.setup.plugin import PluginInstall, PluginUninstall, Ran
from oo_ratchet.setup.process import SystemShell

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

PLUGIN = "oo-ratchet@punt-labs"
REWRITE = {
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "url.https://github.com/.insteadOf",
    "GIT_CONFIG_VALUE_0": "git@github.com:",
}
LIST = "claude plugin list --json"
MARKETS = "claude plugin marketplace list --json"


def listing(*entries: tuple[str, str, bool]) -> Ran:
    """Return ``claude plugin list --json`` naming (id, scope, enabled) entries."""
    rows = [{"id": i, "scope": s, "enabled": e} for i, s, e in entries]
    return Ran(0, json.dumps(rows), "")


def markets(*entries: tuple[str, str]) -> Ran:
    """Return ``claude plugin marketplace list --json`` naming (name, repo)."""
    rows = [{"name": n, "source": "github", "repo": r} for n, r in entries]
    return Ran(0, json.dumps(rows), "")


EMPTY = Ran(0, "[]", "")
LISTED = listing((PLUGIN, "user", True))
SSH_OK = Ran(1, "", "Hi you! You've successfully authenticated, but no shell.")
MARKET = markets(("punt-labs", "punt-labs/claude-plugins"))


class FakeShell:
    """A shell whose programs answer from a script and log every call."""

    _found: set[str]
    _answers: dict[str, Ran]
    _settings: dict[str, str]
    _calls: list[tuple[str, dict[str, str], float]]

    def __new__(
        cls,
        found: Sequence[str] = ("claude", "git", "ssh"),
        answers: Mapping[str, Ran] | None = None,
        settings: Mapping[str, str] | None = None,
    ) -> Self:
        """Find ``found``; answer each joined command line from ``answers``."""
        self = super().__new__(cls)
        self._found = set(found)
        self._answers = {MARKETS: EMPTY, LIST: EMPTY, **(answers or {})}
        self._settings = dict(settings or {})
        self._calls = []
        return self

    def found(self, name: str) -> bool:
        """Return whether ``name`` is on the fake PATH."""
        return name in self._found

    def setting(self, name: str) -> str | None:
        """Return the fake environment's ``name``."""
        return self._settings.get(name)

    def run(self, args: Sequence[str], env: Mapping[str, str], timeout: float) -> Ran:
        """Log the call and return its scripted answer (exit 0, no output)."""
        line = " ".join(args)
        self._calls.append((line, dict(env), timeout))
        for prefix, answer in self._answers.items():
            if line.startswith(prefix):
                return answer
        return Ran(0, "", "")

    def lines(self) -> list[str]:
        """Return each logged command line."""
        return [line for line, _, _ in self._calls]

    def env_of(self, prefix: str) -> dict[str, str]:
        """Return the environment of the first call starting with ``prefix``."""
        return next(env for line, env, _ in self._calls if line.startswith(prefix))

    def timeout_of(self, prefix: str) -> float:
        """Return the timeout of the first call starting with ``prefix``."""
        return next(t for line, _, t in self._calls if line.startswith(prefix))


class Listing(FakeShell):
    """A shell whose ``claude plugin list --json`` answers change call by call."""

    _lists: list[Ran]

    def __new__(
        cls, lists: Sequence[Ran], answers: Mapping[str, Ran] | None = None
    ) -> Self:
        """Answer the plugin listing from ``lists`` in order, the rest as scripted."""
        self = super().__new__(cls, answers=answers)
        self._lists = list(lists)
        return self

    def run(self, args: Sequence[str], env: Mapping[str, str], timeout: float) -> Ran:
        """Answer the plugin listing from the next scripted answer."""
        answer = super().run(args, env, timeout)
        if " ".join(args) == LIST:
            return self._lists.pop(0)
        return answer


def _install(shell: FakeShell, *, no_plugin: bool = False) -> tuple[bool, str]:
    outcome = PluginInstall(shell, no_plugin=no_plugin).run()
    return outcome.ok, outcome.message


def test_no_plugin_flag_skips_every_plugin_command() -> None:
    shell = FakeShell()
    ok, message = _install(shell, no_plugin=True)
    assert ok
    assert message.startswith("CLI installed; plugin skipped (--no-plugin)")
    assert message.endswith("Add it later with: oo-ratchet install")
    assert shell.lines() == []


def test_the_environment_switch_skips_only_when_exactly_one() -> None:
    skipped = FakeShell(settings={"OO_RATCHET_NO_PLUGIN": "1"})
    assert "OO_RATCHET_NO_PLUGIN=1" in _install(skipped)[1]
    assert skipped.lines() == []
    other = FakeShell(settings={"OO_RATCHET_NO_PLUGIN": "yes"}, answers={LIST: LISTED})
    assert _install(other)[0]
    assert f"claude plugin install {PLUGIN} --scope user" in other.lines()


def test_a_switch_that_is_set_but_not_one_warns_and_installs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    for value in ("true", "yes", "0", " 1"):
        caplog.clear()
        shell = FakeShell(
            settings={"OO_RATCHET_NO_PLUGIN": value}, answers={LIST: LISTED}
        )
        with caplog.at_level(logging.WARNING):
            ok, _ = _install(shell)
        assert ok, value
        assert f"claude plugin install {PLUGIN} --scope user" in shell.lines()
        assert f"OO_RATCHET_NO_PLUGIN is {value!r}" in caplog.text, value
        assert "only 1 skips the plugin" in caplog.text, value


def test_an_unset_empty_or_one_switch_says_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    for settings in ({}, {"OO_RATCHET_NO_PLUGIN": ""}, {"OO_RATCHET_NO_PLUGIN": "1"}):
        shell = FakeShell(settings=settings, answers={LIST: LISTED, "ssh": SSH_OK})
        with caplog.at_level(logging.WARNING):
            _install(shell)
    assert "OO_RATCHET_NO_PLUGIN" not in caplog.text


def test_a_missing_claude_or_git_skips_with_the_reason() -> None:
    no_claude = FakeShell(found=("git",))
    assert "plugin skipped (claude not found)" in _install(no_claude)[1]
    no_git = FakeShell(found=("claude",))
    assert "plugin skipped (git not found)" in _install(no_git)[1]
    assert no_claude.lines() == no_git.lines() == []


def test_a_fresh_machine_adds_the_marketplace_and_installs() -> None:
    shell = FakeShell(answers={"ssh": SSH_OK, LIST: LISTED})
    ok, _ = _install(shell)
    assert ok
    claude = [line for line in shell.lines() if line.startswith("claude")]
    assert claude == [
        LIST,
        MARKETS,
        "claude plugin marketplace add punt-labs/claude-plugins",
        f"claude plugin uninstall {PLUGIN} --scope user",
        f"claude plugin install {PLUGIN} --scope user",
        LIST,
    ]


def test_a_registered_marketplace_is_updated_not_added() -> None:
    shell = FakeShell(answers={MARKETS: MARKET, LIST: LISTED})
    assert _install(shell)[0]
    assert "claude plugin marketplace update punt-labs" in shell.lines()
    assert not any("marketplace add" in line for line in shell.lines())


def test_a_marketplace_registered_by_url_is_ours_and_updated() -> None:
    """``owner/repo``, the https URL and the ssh URL, with or without ``.git``."""
    for url in (
        "https://github.com/punt-labs/claude-plugins",
        "https://github.com/punt-labs/claude-plugins.git",
        "git@github.com:punt-labs/claude-plugins",
        "git@github.com:punt-labs/claude-plugins.git",
        "punt-labs/claude-plugins.git",
    ):
        row = {"name": "punt-labs", "source": "git", "url": url}
        shell = FakeShell(
            answers={MARKETS: Ran(0, json.dumps([row]), ""), LIST: LISTED}
        )
        assert _install(shell)[0], url
        assert "claude plugin marketplace update punt-labs" in shell.lines(), url


def test_no_ssh_on_path_takes_the_https_fallback() -> None:
    shell = FakeShell(found=("claude", "git"), answers={LIST: LISTED})
    assert _install(shell)[0]
    install = f"claude plugin install {PLUGIN} --scope user"
    assert install in shell.lines()
    assert REWRITE.items() <= shell.env_of(install).items()
    assert not any(line.startswith("ssh") for line in shell.lines())


def test_a_marketplace_of_another_name_from_the_same_repo_is_not_ours() -> None:
    other = markets(("punt-labs-dev", "punt-labs/claude-plugins"))
    shell = FakeShell(answers={MARKETS: other, LIST: LISTED})
    assert _install(shell)[0]
    assert "claude plugin marketplace add punt-labs/claude-plugins" in shell.lines()


def test_a_punt_labs_marketplace_from_another_source_fails_and_is_kept() -> None:
    shell = FakeShell(
        answers={MARKETS: markets(("punt-labs", "someone/else")), LIST: LISTED}
    )
    ok, message = _install(shell)
    assert not ok
    assert "someone/else" in message
    assert "punt-labs/claude-plugins" in message
    assert not any("marketplace add" in line for line in shell.lines())
    assert not any("marketplace update" in line for line in shell.lines())
    assert not any(line.startswith("claude plugin install") for line in shell.lines())


def test_an_unreadable_marketplace_listing_fails_closed() -> None:
    shell = FakeShell(answers={MARKETS: Ran(0, "punt-labs (github)", "")})
    ok, message = _install(shell)
    assert not ok
    assert "JSON" in message
    assert not any(line.startswith("claude plugin install") for line in shell.lines())


def test_an_absent_plugin_is_not_uninstalled_first() -> None:
    shell = Listing([EMPTY, LISTED])
    assert _install(shell)[0]
    assert not any("uninstall" in line for line in shell.lines())


def test_a_project_scope_plugin_is_not_the_user_install() -> None:
    project = listing((PLUGIN, "project", True))
    both = listing((PLUGIN, "project", True), (PLUGIN, "user", True))
    shell = Listing([project, both])
    assert _install(shell)[0]
    assert not any("uninstall" in line for line in shell.lines())
    assert f"claude plugin install {PLUGIN} --scope user" in shell.lines()


def test_a_project_scope_plugin_does_not_pass_the_after_check() -> None:
    shell = FakeShell(answers={LIST: listing((PLUGIN, "project", True))})
    ok, message = _install(shell)
    assert not ok
    assert "not listed" in message


def test_a_disabled_user_scope_plugin_is_installed_and_reinstalled() -> None:
    disabled = listing((PLUGIN, "user", False))
    shell = Listing([disabled, LISTED])
    assert _install(shell)[0]
    assert f"claude plugin uninstall {PLUGIN} --scope user" in shell.lines()


def test_the_dev_plugin_is_not_the_plugin() -> None:
    shell = FakeShell(answers={LIST: listing((f"{PLUGIN}-dev", "user", True))})
    ok, message = _install(shell)
    assert not ok
    assert "not listed" in message
    assert not any("uninstall" in line for line in shell.lines())


def test_an_unreadable_plugin_listing_fails_closed() -> None:
    shell = FakeShell(answers={LIST: Ran(0, f"  {PLUGIN}\n", "")})
    ok, message = _install(shell)
    assert not ok
    assert "JSON" in message
    assert not any(line.startswith("claude plugin install") for line in shell.lines())


def test_a_plugin_listing_that_is_not_a_list_of_objects_fails_closed() -> None:
    for printed, problem in (
        ('{"id": "oo-ratchet@punt-labs"}', "JSON that is not a list"),
        ('["oo-ratchet@punt-labs"]', "a JSON list holding a non-object"),
    ):
        shell = FakeShell(answers={LIST: Ran(0, printed, "")})
        ok, message = _install(shell)
        assert not ok
        assert problem in message


def test_a_bad_plugin_listing_fails_before_the_marketplace_changes() -> None:
    """The listing is read and checked first, so a failure changes nothing."""
    for market in (EMPTY, MARKET):
        for bad in (Ran(0, "not json", ""), Ran(1, "", "claude: listing broke")):
            shell = FakeShell(answers={MARKETS: market, LIST: bad})
            ok, _ = _install(shell)
            assert not ok
            changed = [
                line
                for line in shell.lines()
                if line.startswith("claude") and line not in (LIST, MARKETS)
            ]
            assert changed == [], (market, bad)


def test_a_failed_uninstall_of_the_old_plugin_fails_the_install() -> None:
    shell = FakeShell(
        answers={
            LIST: LISTED,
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
            LIST: LISTED,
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


def test_without_ssh_the_rewrite_goes_to_claude_through_the_environment(
    caplog: pytest.LogCaptureFixture,
) -> None:
    shell = FakeShell(answers={LIST: LISTED})
    with caplog.at_level(logging.WARNING):
        assert _install(shell)[0]
    probe = next(line for line in shell.lines() if line.startswith("ssh"))
    assert "StrictHostKeyChecking=yes" in probe
    assert "BatchMode=yes" in probe
    for line in shell.lines():
        if line.startswith("claude"):
            assert REWRITE.items() <= shell.env_of(line).items()
    assert not any(line.startswith("git config") for line in shell.lines())
    assert "using HTTPS" in caplog.text


def test_with_ssh_no_rewrite_is_passed_and_nothing_is_said(
    caplog: pytest.LogCaptureFixture,
) -> None:
    shell = FakeShell(answers={"ssh": SSH_OK, LIST: LISTED})
    with caplog.at_level(logging.WARNING):
        assert _install(shell)[0]
    assert "GIT_CONFIG_COUNT" not in shell.env_of("claude plugin install")
    assert "HTTPS" not in caplog.text


def test_the_rewrite_follows_the_callers_git_config_entries() -> None:
    shell = FakeShell(answers={LIST: LISTED}, settings={"GIT_CONFIG_COUNT": "2"})
    assert _install(shell)[0]
    env = shell.env_of("claude plugin install")
    assert env["GIT_CONFIG_COUNT"] == "3"
    assert env["GIT_CONFIG_KEY_2"] == "url.https://github.com/.insteadOf"
    assert env["GIT_CONFIG_VALUE_2"] == "git@github.com:"
    assert "GIT_CONFIG_KEY_0" not in env
    assert "GIT_CONFIG_KEY_1" not in env


def test_a_malformed_git_config_count_fails() -> None:
    # "²" and "٣" are digits to str.isdigit(); int() refuses the first and reads
    # the second as 3, but git takes ASCII decimal digits only.
    for count in ("two", "²", "٣", "-1", " 1"):
        shell = FakeShell(answers={LIST: LISTED}, settings={"GIT_CONFIG_COUNT": count})
        ok, message = _install(shell)
        assert not ok, count
        assert "GIT_CONFIG_COUNT" in message
        assert not any(line.startswith("claude") for line in shell.lines())


def test_git_never_prompts_under_claude() -> None:
    for answers in ({LIST: LISTED}, {"ssh": SSH_OK, LIST: LISTED}):
        shell = FakeShell(answers=answers)
        assert _install(shell)[0]
        for line in shell.lines():
            assert shell.env_of(line).get("GIT_TERMINAL_PROMPT") == "0", line
    uninstall = FakeShell(answers={LIST: LISTED})
    assert PluginUninstall(uninstall).run().ok
    for line in uninstall.lines():
        assert uninstall.env_of(line).get("GIT_TERMINAL_PROMPT") == "0", line


def test_the_ssh_probe_has_a_short_timeout() -> None:
    shell = FakeShell(answers={LIST: LISTED})
    assert _install(shell)[0]
    assert shell.timeout_of("ssh") <= 15
    assert shell.timeout_of("claude plugin install") >= 600


def test_a_timed_out_program_is_a_failed_run_not_an_exception(tmp_path: Path) -> None:
    sleeper = tmp_path / "sleeper"
    sleeper.write_text("#!/bin/sh\nsleep 5\n")
    sleeper.chmod(0o755)
    shell = SystemShell({"PATH": f"{tmp_path}:{os.environ['PATH']}"})
    ran = shell.run(["sleeper"], {}, 0.5)
    assert not ran.ok
    assert "timed out" in ran.text()


def test_undecodable_output_is_replaced_not_raised(tmp_path: Path) -> None:
    garbled = tmp_path / "garbled"
    garbled.write_text("#!/bin/sh\nprintf 'ok \\377\\376'\nprintf 'bad \\377' >&2\n")
    garbled.chmod(0o755)
    shell = SystemShell({"PATH": f"{tmp_path}:{os.environ['PATH']}"})
    ran = shell.run(["garbled"], {}, 10.0)
    assert ran.ok
    assert ran.out == "ok ��"
    assert ran.err == "bad �"


def test_text_shows_both_streams() -> None:
    assert Ran(1, "out line", "err line").text() == "err line\nout line"
    assert Ran(1, "", "err line").text() == "err line"
    assert Ran(1, "out line", "").text() == "out line"
    assert Ran(3, " ", "").text() == "exit 3"


def test_uninstall_removes_an_installed_plugin() -> None:
    shell = FakeShell(answers={LIST: LISTED})
    outcome = PluginUninstall(shell).run()
    assert outcome.ok
    assert f"claude plugin uninstall {PLUGIN} --scope user" in shell.lines()
    assert "uv tool uninstall punt-oo-ratchet" in outcome.message


def test_uninstall_of_an_absent_plugin_succeeds() -> None:
    shell = FakeShell()
    outcome = PluginUninstall(shell).run()
    assert outcome.ok
    assert "not installed" in outcome.message
    assert not any("uninstall" in line for line in shell.lines())


def test_uninstall_leaves_a_project_scope_plugin_and_succeeds() -> None:
    shell = FakeShell(answers={LIST: listing((PLUGIN, "project", True))})
    outcome = PluginUninstall(shell).run()
    assert outcome.ok
    assert outcome.plugin == "absent"
    assert "user scope" in outcome.message
    assert not any("uninstall" in line for line in shell.lines())


def test_uninstall_of_an_unreadable_listing_fails() -> None:
    shell = FakeShell(answers={LIST: Ran(0, "not json", "")})
    outcome = PluginUninstall(shell).run()
    assert not outcome.ok
    assert "JSON" in outcome.message


def test_uninstall_without_claude_succeeds_with_a_note() -> None:
    outcome = PluginUninstall(FakeShell(found=())).run()
    assert outcome.ok
    assert "claude not found" in outcome.message


def test_a_failed_uninstall_fails() -> None:
    shell = FakeShell(
        answers={
            LIST: LISTED,
            "claude plugin uninstall": Ran(1, "", "cannot remove"),
        }
    )
    outcome = PluginUninstall(shell).run()
    assert not outcome.ok
    assert "cannot remove" in outcome.message


REMOVE_MARKET = "claude plugin marketplace remove punt-labs"


def test_uninstall_of_the_last_punt_labs_plugin_removes_the_marketplace() -> None:
    shell = Listing([LISTED, EMPTY], answers={MARKETS: MARKET})
    outcome = PluginUninstall(shell).run()
    assert outcome.ok, outcome.message
    assert shell.lines()[-2:] == [MARKETS, REMOVE_MARKET]
    assert "marketplace punt-labs removed" in outcome.message
    assert "uv tool uninstall punt-oo-ratchet" in outcome.message


def test_uninstall_keeps_the_marketplace_while_a_punt_labs_plugin_remains() -> None:
    for remaining in (("vox@punt-labs", "user", True), (PLUGIN, "project", False)):
        shell = Listing([LISTED, listing(remaining)], answers={MARKETS: MARKET})
        outcome = PluginUninstall(shell).run()
        assert outcome.ok, remaining
        assert REMOVE_MARKET not in shell.lines(), remaining
        assert "marketplace punt-labs kept" in outcome.message, remaining


def test_uninstall_leaves_a_punt_labs_marketplace_from_another_source() -> None:
    other = markets(("punt-labs", "someone/fork"))
    shell = Listing([LISTED, EMPTY], answers={MARKETS: other})
    outcome = PluginUninstall(shell).run()
    assert outcome.ok
    assert REMOVE_MARKET not in shell.lines()
    assert "removed" not in outcome.message.split("uninstalled", 1)[1]


def test_uninstall_without_the_marketplace_removes_nothing_more() -> None:
    shell = Listing([LISTED, EMPTY], answers={MARKETS: EMPTY})
    outcome = PluginUninstall(shell).run()
    assert outcome.ok
    assert REMOVE_MARKET not in shell.lines()


def test_uninstall_of_an_absent_plugin_still_retires_the_marketplace() -> None:
    """A rerun after a failed marketplace step finishes it: the plugin is gone."""
    shell = Listing([EMPTY, EMPTY], answers={MARKETS: MARKET})
    outcome = PluginUninstall(shell).run()
    assert outcome.ok, outcome.message
    assert outcome.plugin == "absent"
    assert shell.lines()[-2:] == [MARKETS, REMOVE_MARKET]
    assert "not installed" in outcome.message
    assert "marketplace punt-labs removed" in outcome.message


def test_uninstall_of_an_absent_plugin_keeps_a_marketplace_still_in_use() -> None:
    vox = listing(("vox@punt-labs", "user", True))
    shell = Listing([vox, vox], answers={MARKETS: MARKET})
    outcome = PluginUninstall(shell).run()
    assert outcome.ok
    assert REMOVE_MARKET not in shell.lines()
    assert "marketplace punt-labs kept for vox@punt-labs" in outcome.message


def test_a_failed_marketplace_step_says_the_plugin_is_gone_and_a_rerun_finishes() -> (
    None
):
    broke = {MARKETS: MARKET, REMOVE_MARKET: Ran(1, "", "cannot remove market")}
    first = PluginUninstall(Listing([LISTED, EMPTY], answers=broke)).run()
    assert not first.ok
    assert f"{PLUGIN} was uninstalled" in first.message
    assert "cannot remove market" in first.message
    assert "run oo-ratchet uninstall again" in first.message
    rerun = Listing([EMPTY, EMPTY], answers={MARKETS: MARKET})
    second = PluginUninstall(rerun).run()
    assert second.ok
    assert rerun.lines()[-1] == REMOVE_MARKET


def test_uninstall_fails_when_a_listing_after_the_removal_fails() -> None:
    cases = (
        Listing([LISTED, Ran(1, "", "list broke")], answers={MARKETS: MARKET}),
        Listing([LISTED, EMPTY], answers={MARKETS: Ran(1, "", "markets broke")}),
        Listing([LISTED, Ran(0, "garbage", "")], answers={MARKETS: MARKET}),
    )
    for shell, said in zip(cases, ("list broke", "markets broke", "JSON"), strict=True):
        outcome = PluginUninstall(shell).run()
        assert not outcome.ok, said
        assert said in outcome.message
        assert REMOVE_MARKET not in shell.lines()


def test_uninstall_fails_when_the_marketplace_removal_fails() -> None:
    answers = {MARKETS: MARKET, REMOVE_MARKET: Ran(1, "", "cannot remove market")}
    outcome = PluginUninstall(Listing([LISTED, EMPTY], answers=answers)).run()
    assert not outcome.ok
    assert "cannot remove market" in outcome.message


HUGE = "1" * 5000
"""A decimal past Python's int-string digit limit (4300)."""


def test_a_listing_with_an_oversized_number_fails_closed_naming_it() -> None:
    shell = FakeShell(answers={LIST: Ran(0, f"[{HUGE}]", "")})
    ok, message = _install(shell)
    assert not ok
    assert "claude plugin list --json printed no JSON" in message


def test_an_oversized_git_config_count_fails_closed() -> None:
    shell = FakeShell(
        found=("claude", "git"),
        answers={LIST: LISTED},
        settings={"GIT_CONFIG_COUNT": HUGE},
    )
    ok, message = _install(shell)
    assert not ok
    assert "GIT_CONFIG_COUNT" in message
    assert not any(line.startswith("claude plugin install") for line in shell.lines())


def test_a_count_git_cannot_hold_fails_closed_naming_it() -> None:
    """git reads GIT_CONFIG_COUNT as a C int; a count past that is no count."""
    for count in ("9" * 4300, "2147483647", "2147483648"):
        shell = FakeShell(
            found=("claude", "git"),
            answers={LIST: LISTED},
            settings={"GIT_CONFIG_COUNT": count},
        )
        ok, message = _install(shell)
        assert not ok, count[:12]
        assert "GIT_CONFIG_COUNT" in message, count[:12]
        assert not any(
            line.startswith("claude plugin install") for line in shell.lines()
        )


def test_the_largest_count_git_holds_still_appends_after_it() -> None:
    shell = FakeShell(
        found=("claude", "git"),
        answers={LIST: LISTED},
        settings={"GIT_CONFIG_COUNT": "2147483646"},
    )
    assert _install(shell)[0]
    install = f"claude plugin install {PLUGIN} --scope user"
    assert shell.env_of(install)["GIT_CONFIG_COUNT"] == "2147483647"
