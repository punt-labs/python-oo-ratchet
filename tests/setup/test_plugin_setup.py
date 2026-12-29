"""`oo-ratchet install` and `uninstall` against a scripted shell: no real claude."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Self

import pytest

from oo_ratchet.setup.plugin import PluginInstall, Ran, uninstall_plugin
from oo_ratchet.setup.process import SystemShell

if TYPE_CHECKING:
    from pathlib import Path

PLUGIN = "oo-ratchet@punt-labs"
LIST = "claude plugin list --json"
URL = "https://github.com/punt-labs/claude-plugins.git"
ADD = f"claude plugin marketplace add {URL}"
MARKETS = "claude plugin marketplace list --json"


def listing(*entries: tuple[str, str, bool]) -> Ran:
    """Return ``claude plugin list --json`` naming (id, scope, enabled) entries."""
    rows = [{"id": i, "scope": s, "enabled": e} for i, s, e in entries]
    return Ran(0, json.dumps(rows), "")


def by_url(url: str) -> Ran:
    """Return a marketplace listing with punt-labs registered from the git ``url``."""
    return Ran(0, json.dumps([{"name": "punt-labs", "source": "git", "url": url}]), "")


def markets(*entries: tuple[str, str]) -> Ran:
    """Return ``claude plugin marketplace list --json`` naming (name, repo)."""
    rows = [{"name": n, "source": "github", "repo": r} for n, r in entries]
    return Ran(0, json.dumps(rows), "")


EMPTY = Ran(0, "[]", "")
LISTED = listing((PLUGIN, "user", True))
MARKET = by_url(URL)
SHORTHAND = markets(("punt-labs", "punt-labs/claude-plugins"))


class FakeShell:
    """A shell whose programs answer from a script and log every call."""

    _found: set[str]
    _answers: dict[str, Ran]
    _settings: dict[str, str]
    _calls: list[tuple[str, float]]

    def __new__(
        cls,
        found: Sequence[str] = ("claude", "git"),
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

    def run(self, args: Sequence[str], timeout: float) -> Ran:
        """Log the call and return its scripted answer (exit 0, no output)."""
        line = " ".join(args)
        self._calls.append((line, timeout))
        for prefix, answer in self._answers.items():
            if line.startswith(prefix):
                return answer
        return Ran(0, "", "")

    def lines(self) -> list[str]:
        """Return each logged command line."""
        return [line for line, _ in self._calls]

    def timeout_of(self, prefix: str) -> float:
        """Return the timeout of the first call starting with ``prefix``."""
        return next(t for line, t in self._calls if line.startswith(prefix))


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

    def run(self, args: Sequence[str], timeout: float) -> Ran:
        """Answer the plugin listing from the next scripted answer."""
        answer = super().run(args, timeout)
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
        shell = FakeShell(settings=settings, answers={LIST: LISTED})
        with caplog.at_level(logging.WARNING):
            _install(shell)
    assert "OO_RATCHET_NO_PLUGIN" not in caplog.text


def test_a_missing_claude_or_git_skips_with_the_reason() -> None:
    no_claude = FakeShell(found=("git",))
    assert "plugin skipped (claude not found)" in _install(no_claude)[1]
    no_git = FakeShell(found=("claude",))
    assert "plugin skipped (git not found)" in _install(no_git)[1]
    assert no_claude.lines() == no_git.lines() == []


UPDATE = "claude plugin marketplace update punt-labs"


def test_a_fresh_machine_adds_the_marketplace_by_https_url_and_installs() -> None:
    shell = FakeShell(answers={LIST: LISTED})
    ok, _ = _install(shell)
    assert ok
    assert shell.lines() == [
        LIST,
        MARKETS,
        ADD,
        f"claude plugin uninstall {PLUGIN} --scope user",
        f"claude plugin install {PLUGIN} --scope user",
        LIST,
    ]


def entry(source: str, field: str, value: str) -> Ran:
    """Return a marketplace listing with one punt-labs entry of type ``source``."""
    row = {"name": "punt-labs", "source": source, field: value}
    return Ran(0, json.dumps([row]), "")


OUR_URLS = [
    f"{prefix}punt-labs/claude-plugins{suffix}"
    for prefix, suffixes in (
        ("https://github.com/", ("", ".git", "/", ".git/")),
        ("http://github.com/", ("", ".git", "/", ".git/")),
        ("git@github.com:", ("", ".git")),
        ("ssh://git@github.com/", ("", ".git")),
    )
    for suffix in suffixes
]


@pytest.mark.parametrize(
    "registered",
    [
        SHORTHAND,
        entry("github", "repo", "Punt-Labs/Claude-Plugins"),
        entry("git", "url", "HTTPS://GitHub.com/Punt-Labs/Claude-Plugins.GIT"),
        *(entry("git", "url", url) for url in OUR_URLS),
    ],
    ids=lambda ran: ran.out,
)
def test_an_existing_registration_of_our_repository_is_only_updated(
    registered: Ran,
) -> None:
    """Claude Code refuses ``add`` over another source, so the source is kept."""
    shell = FakeShell(answers={MARKETS: registered, LIST: LISTED})
    assert _install(shell)[0]
    assert shell.lines()[2] == UPDATE
    assert not any("marketplace add" in line for line in shell.lines())
    assert not any("marketplace remove" in line for line in shell.lines())


NOT_OURS = [
    entry("github", "repo", "someone/claude-plugins"),
    entry("github", "repo", "punt-labs/claude-plugins-fork"),
    entry("git", "url", "https://github.com/someone/claude-plugins.git"),
    entry("git", "url", "https://example.com/punt-labs/claude-plugins.git"),
    entry("directory", "path", "punt-labs/claude-plugins"),
    entry("file", "path", "punt-labs/claude-plugins"),
    entry("url", "url", "https://github.com/punt-labs/claude-plugins"),
    entry("directory", "repo", "punt-labs/claude-plugins"),
]


@pytest.mark.parametrize("registered", NOT_OURS, ids=lambda ran: ran.out)
def test_install_and_uninstall_leave_a_marketplace_that_is_not_ours(
    registered: Ran,
) -> None:
    shell = FakeShell(answers={MARKETS: registered, LIST: LISTED})
    assert not _install(shell)[0]
    assert shell.lines() == [LIST, MARKETS]
    removing = Listing([LISTED, EMPTY], answers={MARKETS: registered})
    assert uninstall_plugin(removing).ok
    assert REMOVE_MARKET not in removing.lines()


def test_a_failed_add_is_reported_and_stops_the_install() -> None:
    shell = FakeShell(answers={LIST: LISTED, ADD: Ran(1, "", "clone failed")})
    ok, message = _install(shell)
    assert not ok
    assert message == f"{ADD} failed: clone failed"
    assert shell.lines() == [LIST, MARKETS, ADD]


def test_a_failed_update_keeps_claudes_output_and_says_what_to_do_next() -> None:
    broke = Ran(1, "", "Permission denied (publickey).")
    shell = FakeShell(answers={MARKETS: SHORTHAND, LIST: LISTED, UPDATE: broke})
    ok, message = _install(shell)
    assert not ok
    assert message == (
        f"{UPDATE} failed: Permission denied (publickey).\n"
        f"Run {UPDATE} to see the cause; if the registration uses an SSH address "
        "that no longer works, that is the likely cause."
    )
    assert "marketplace remove" not in message
    assert shell.lines() == [LIST, MARKETS, UPDATE]


def test_a_marketplace_of_another_name_from_the_same_repo_is_not_ours() -> None:
    other = markets(("punt-labs-dev", "punt-labs/claude-plugins"))
    shell = FakeShell(answers={MARKETS: other, LIST: LISTED})
    assert _install(shell)[0]
    assert ADD in shell.lines()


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


def test_a_claude_command_may_take_a_slow_clone() -> None:
    shell = FakeShell(answers={LIST: LISTED})
    assert _install(shell)[0]
    assert shell.timeout_of("claude plugin install") >= 600


def test_a_timed_out_program_is_a_failed_run_not_an_exception(tmp_path: Path) -> None:
    sleeper = tmp_path / "sleeper"
    sleeper.write_text("#!/bin/sh\nsleep 5\n")
    sleeper.chmod(0o755)
    shell = SystemShell({"PATH": f"{tmp_path}:{os.environ['PATH']}"})
    ran = shell.run(["sleeper"], 0.5)
    assert not ran.ok
    assert "timed out" in ran.text()


def test_undecodable_output_is_replaced_not_raised(tmp_path: Path) -> None:
    garbled = tmp_path / "garbled"
    garbled.write_text("#!/bin/sh\nprintf 'ok \\377\\376'\nprintf 'bad \\377' >&2\n")
    garbled.chmod(0o755)
    shell = SystemShell({"PATH": f"{tmp_path}:{os.environ['PATH']}"})
    ran = shell.run(["garbled"], 10.0)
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
    outcome = uninstall_plugin(shell)
    assert outcome.ok
    assert f"claude plugin uninstall {PLUGIN} --scope user" in shell.lines()
    assert "uv tool uninstall punt-oo-ratchet" in outcome.message


def test_uninstall_of_an_absent_plugin_succeeds() -> None:
    shell = FakeShell()
    outcome = uninstall_plugin(shell)
    assert outcome.ok
    assert "not installed" in outcome.message
    assert not any("uninstall" in line for line in shell.lines())


def test_uninstall_leaves_a_project_scope_plugin_and_succeeds() -> None:
    shell = FakeShell(answers={LIST: listing((PLUGIN, "project", True))})
    outcome = uninstall_plugin(shell)
    assert outcome.ok
    assert outcome.plugin == "absent"
    assert "user scope" in outcome.message
    assert not any("uninstall" in line for line in shell.lines())


def test_uninstall_of_an_unreadable_listing_fails() -> None:
    shell = FakeShell(answers={LIST: Ran(0, "not json", "")})
    outcome = uninstall_plugin(shell)
    assert not outcome.ok
    assert "JSON" in outcome.message


def test_uninstall_without_claude_succeeds_with_a_note() -> None:
    outcome = uninstall_plugin(FakeShell(found=()))
    assert outcome.ok
    assert "claude not found" in outcome.message


def test_a_failed_uninstall_fails() -> None:
    shell = FakeShell(
        answers={
            LIST: LISTED,
            "claude plugin uninstall": Ran(1, "", "cannot remove"),
        }
    )
    outcome = uninstall_plugin(shell)
    assert not outcome.ok
    assert "cannot remove" in outcome.message


REMOVE_MARKET = "claude plugin marketplace remove punt-labs"


def test_uninstall_of_the_last_punt_labs_plugin_removes_the_marketplace() -> None:
    shell = Listing([LISTED, EMPTY], answers={MARKETS: MARKET})
    outcome = uninstall_plugin(shell)
    assert outcome.ok, outcome.message
    assert shell.lines()[-2:] == [MARKETS, REMOVE_MARKET]
    assert "marketplace punt-labs removed" in outcome.message
    assert "uv tool uninstall punt-oo-ratchet" in outcome.message


def test_uninstall_keeps_the_marketplace_while_a_punt_labs_plugin_remains() -> None:
    for remaining in (("vox@punt-labs", "user", True), (PLUGIN, "project", False)):
        shell = Listing([LISTED, listing(remaining)], answers={MARKETS: MARKET})
        outcome = uninstall_plugin(shell)
        assert outcome.ok, remaining
        assert REMOVE_MARKET not in shell.lines(), remaining
        assert "marketplace punt-labs kept" in outcome.message, remaining


def test_uninstall_leaves_a_punt_labs_marketplace_from_another_source() -> None:
    other = markets(("punt-labs", "someone/fork"))
    shell = Listing([LISTED, EMPTY], answers={MARKETS: other})
    outcome = uninstall_plugin(shell)
    assert outcome.ok
    assert REMOVE_MARKET not in shell.lines()
    assert "removed" not in outcome.message.split("uninstalled", 1)[1]


def test_uninstall_without_the_marketplace_removes_nothing_more() -> None:
    shell = Listing([LISTED, EMPTY], answers={MARKETS: EMPTY})
    outcome = uninstall_plugin(shell)
    assert outcome.ok
    assert REMOVE_MARKET not in shell.lines()


def test_uninstall_of_an_absent_plugin_still_retires_the_marketplace() -> None:
    """A rerun after a failed marketplace step finishes it: the plugin is gone."""
    shell = Listing([EMPTY, EMPTY], answers={MARKETS: MARKET})
    outcome = uninstall_plugin(shell)
    assert outcome.ok, outcome.message
    assert outcome.plugin == "absent"
    assert shell.lines()[-2:] == [MARKETS, REMOVE_MARKET]
    assert "not installed" in outcome.message
    assert "marketplace punt-labs removed" in outcome.message


def test_uninstall_of_an_absent_plugin_keeps_a_marketplace_still_in_use() -> None:
    vox = listing(("vox@punt-labs", "user", True))
    shell = Listing([vox, vox], answers={MARKETS: MARKET})
    outcome = uninstall_plugin(shell)
    assert outcome.ok
    assert REMOVE_MARKET not in shell.lines()
    assert "marketplace punt-labs kept for vox@punt-labs" in outcome.message


def test_a_failed_marketplace_step_says_the_plugin_is_gone_and_a_rerun_finishes() -> (
    None
):
    broke = {MARKETS: MARKET, REMOVE_MARKET: Ran(1, "", "cannot remove market")}
    first = uninstall_plugin(Listing([LISTED, EMPTY], answers=broke))
    assert not first.ok
    assert f"{PLUGIN} was uninstalled" in first.message
    assert "cannot remove market" in first.message
    assert "run oo-ratchet uninstall again" in first.message
    rerun = Listing([EMPTY, EMPTY], answers={MARKETS: MARKET})
    second = uninstall_plugin(rerun)
    assert second.ok
    assert rerun.lines()[-1] == REMOVE_MARKET


def test_uninstall_fails_when_a_listing_after_the_removal_fails() -> None:
    cases = (
        Listing([LISTED, Ran(1, "", "list broke")], answers={MARKETS: MARKET}),
        Listing([LISTED, EMPTY], answers={MARKETS: Ran(1, "", "markets broke")}),
        Listing([LISTED, Ran(0, "garbage", "")], answers={MARKETS: MARKET}),
    )
    for shell, said in zip(cases, ("list broke", "markets broke", "JSON"), strict=True):
        outcome = uninstall_plugin(shell)
        assert not outcome.ok, said
        assert said in outcome.message
        assert REMOVE_MARKET not in shell.lines()


def test_uninstall_fails_when_the_marketplace_removal_fails() -> None:
    answers = {MARKETS: MARKET, REMOVE_MARKET: Ran(1, "", "cannot remove market")}
    outcome = uninstall_plugin(Listing([LISTED, EMPTY], answers=answers))
    assert not outcome.ok
    assert "cannot remove market" in outcome.message


HUGE = "1" * 5000
"""A decimal past Python's int-string digit limit (4300)."""


def test_a_listing_with_an_oversized_number_fails_closed_naming_it() -> None:
    shell = FakeShell(answers={LIST: Ran(0, f"[{HUGE}]", "")})
    ok, message = _install(shell)
    assert not ok
    assert "claude plugin list --json printed no JSON" in message
