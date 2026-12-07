"""The root command line: help, the version command and an unknown command."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from oo_ratchet import __version__
from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    import pytest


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
    assert "usage: oo-ratchet version [--json]" in done.err


def test_the_version_flag_is_not_a_second_spelling(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--version"]) == 2
    assert "unknown command '--version'" in capsys.readouterr().err


def test_a_bare_invocation_prints_help_and_succeeds(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([]) == 0
    done = capsys.readouterr()
    assert done.out.startswith("usage: oo-ratchet")
    assert done.err == ""


def test_help_lists_the_version_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["-h"]) == 0
    assert "oo-ratchet version [--json]" in capsys.readouterr().out


def test_an_unknown_command_is_a_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["nope"]) == 2
    assert "unknown command 'nope'" in capsys.readouterr().err
