"""The root command line: help, the version command and an unknown command."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import ClassVar, NoReturn

import pytest
from typer import rich_utils

from oo_ratchet import __version__, cli_run
from oo_ratchet.__main__ import main
from oo_ratchet.logging_config import LoggingSetupError


def _never(*_args: object) -> NoReturn:
    """Stand in for the log and the usage event, which these commands never start."""
    msg = "help and version must not start the log or a usage event"
    raise AssertionError(msg)


@pytest.mark.parametrize(
    ("argv", "code"),
    [
        ([], 0),
        (["-h"], 0),
        (["--help"], 0),
        (["version"], 0),
        (["version", "--json"], 0),
        (["version", "-h"], 0),
        (["version", "--help"], 0),
        (["version", "--short"], 2),
        (["version", "--json", "--short"], 2),
        (["nope"], 2),
    ],
)
def test_help_and_version_open_no_log_and_no_usage_event(
    argv: list[str], code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_run, "DiagnosticLog", _never)
    monkeypatch.setattr(cli_run, "Usage", _never)

    assert main(argv) == code


def test_version_prints_the_name_and_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["version"]) == 0
    done = capsys.readouterr()
    assert done.out == f"oo-ratchet {__version__}\n"
    assert done.err == ""


def test_version_json_is_one_object(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["version", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "name": "oo-ratchet",
        "version": __version__,
    }


def test_version_refuses_any_other_argument(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["version", "--short"]) == 2
    done = capsys.readouterr()
    assert done.out == ""
    assert "No such option: --short" in done.err


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_version_help_prints_its_usage_and_succeeds(
    flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["version", flag]) == 0
    done = capsys.readouterr()
    assert "Usage: oo-ratchet version [OPTIONS]" in done.out
    assert "oo-ratchet <version>" in done.out
    assert '{"name": "oo-ratchet", "version": "<version>"}' in done.out
    assert done.err == ""


def test_a_bad_version_argument_under_json_is_one_error_object(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["version", "--json", "--short"]) == 2
    done = capsys.readouterr()
    assert json.loads(done.out) == {
        "error": "No such option: --short (Possible options: --json)"
    }
    assert "No such option: --short" in done.err


def test_the_version_flag_is_not_a_second_spelling(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--version"]) == 2
    assert "No such option: --version" in capsys.readouterr().err


def test_a_bare_invocation_prints_help_and_succeeds(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([]) == 0
    done = capsys.readouterr()
    assert "Usage: oo-ratchet [OPTIONS] COMMAND [ARGS]..." in done.out
    assert done.err == ""


@pytest.mark.parametrize("argv", [[], ["-h"], ["oo", "check", "-h"]])
def test_help_is_plain_text_where_typer_would_force_a_terminal(
    argv: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Typer forces colour under ``GITHUB_ACTIONS``; captured help stays text."""
    monkeypatch.setattr(rich_utils, "FORCE_TERMINAL", True)
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "Usage: oo-ratchet" in out
    assert "\x1b[" not in out


def test_help_lists_the_version_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["-h"]) == 0
    out = capsys.readouterr().out
    assert "version" in out
    assert "Print the installed version" in out


def test_an_unknown_command_is_a_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["nope"]) == 2
    assert "No such command 'nope'" in capsys.readouterr().err


class _CountedUsage:
    """Stand in for ``Usage``: count the events, run the command."""

    events: ClassVar[list[str]] = []

    def __init__(self, *_args: object) -> None:
        """Take the command table, as ``Usage`` does."""

    def start(self, *_args: object) -> None:
        """Open nothing."""

    def stop(self) -> None:
        """Close nothing."""

    def proposal_sink(self) -> None:
        """Hand the command no sink."""

    def run(self, gate: str, call: Callable[[], int]) -> int:
        """Record one event for ``gate`` and run ``call``."""
        self.events.append(gate)
        return call()


def test_help_given_as_an_option_value_records_one_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``-h`` as ``--namespace``'s value runs the verb; that is its only event."""
    _CountedUsage.events.clear()
    monkeypatch.setattr(cli_run, "Usage", _CountedUsage)
    assert main(["oo", "show", "--namespace", "-h", "nowhere"]) == 2
    assert _CountedUsage.events == ["oo"]


def test_help_exits_0_when_the_diagnostic_log_cannot_open(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class _BrokenLog:
        def __init__(self, *_args: object) -> None:
            """Take the level, as ``DiagnosticLog`` does."""

        def configure(self) -> None:
            """Fail as an unwritable log directory does."""
            msg = "read-only"
            raise LoggingSetupError(msg)

    monkeypatch.setattr(cli_run, "DiagnosticLog", _BrokenLog)
    assert main(["oo", "show", "-h"]) == 0
    assert "Usage: oo-ratchet oo show" in capsys.readouterr().out


def test_a_help_flag_a_verb_took_as_a_value_reports_a_broken_log_once(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The verb ran and refused; the ``-h`` it took as a value is not help."""

    class _BrokenLog:
        def __init__(self, *_args: object) -> None:
            """Take the level, as ``DiagnosticLog`` does."""

        def configure(self) -> None:
            """Fail as an unwritable log directory does."""
            msg = "read-only"
            raise LoggingSetupError(msg)

    monkeypatch.setattr(cli_run, "DiagnosticLog", _BrokenLog)
    assert main(["oo", "show", "--namespace", "-h", "nowhere"]) == 2
    assert capsys.readouterr().err.count("cannot open the diagnostic log") == 1


def test_an_unknown_command_records_no_event_for_a_later_noun(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Typer never selected ``oo`` in ``nope oo``: no gate ran, none is counted."""
    _CountedUsage.events.clear()
    monkeypatch.setattr(cli_run, "Usage", _CountedUsage)
    assert main(["nope", "oo"]) == 2
    assert _CountedUsage.events == []
