"""The root command line: help, the version command and an unknown command."""

from __future__ import annotations

import json
from typing import NoReturn

import pytest

from oo_ratchet import __version__, cli_run
from oo_ratchet.__main__ import main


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
