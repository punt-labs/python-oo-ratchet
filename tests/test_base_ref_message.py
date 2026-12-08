"""A base that does not resolve is named the way the user asked for it.

``--base-ref REF`` that does not resolve names REF; origin/main played no
part, so the message neither mentions it nor advises passing ``--base-ref``.
With no ``--base-ref`` the base is the merge base of origin/main and HEAD, and
the message keeps saying so.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox
    from tests.layers_repo import LayersRepo

pytestmark = pytest.mark.slow

GATES = ("oo", "coupling", "suppressions", "layers")
STATE = Path(".punt-labs/oo-ratchet")
NAMED = "FAIL: cannot resolve --base-ref nosuchref with an in-tree baseline present"
DEFAULT = (
    "FAIL: cannot resolve merge-base (origin/main unfetched or stale) with an "
    "in-tree baseline present; fetch origin/main or pass --base-ref"
)
UPDATES = {
    "oo": (
        "FAIL: cannot resolve --base-ref nosuchref with an in-tree baseline "
        "present; run `oo reconcile` for an intentional whole-tree sweep"
    ),
    "coupling": (
        "FAIL: cannot resolve --base-ref nosuchref with a coupling baseline "
        "present; run `coupling rebaseline --reason TEXT` for an intentional "
        "whole-tree reset"
    ),
}


DEFAULT_UPDATES = {
    "oo": (
        "FAIL: cannot resolve base (origin/main unfetched or stale) with "
        "an in-tree baseline present; fetch origin/main, pass --base-ref, "
        "or run `oo reconcile` for an intentional whole-tree sweep"
    ),
    "coupling": (
        "FAIL: cannot resolve base (origin/main unfetched or stale) with a coupling "
        "baseline present; fetch origin/main, pass --base-ref, or run "
        "`coupling rebaseline --reason TEXT` for an intentional whole-tree reset"
    ),
}


def _adopt(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> None:
    """Commit the package as origin/main and write every gate's baseline."""
    repo.write("src/app/kernel.py", "")
    repo.commit_as_origin_main()
    for gate in GATES:
        assert main([gate, "update", "src/app"]) == 0, gate
    repo.commit()
    capsys.readouterr()


def _state() -> dict[str, str]:
    return {p.name: p.read_text() for p in sorted(STATE.iterdir())}


@pytest.mark.parametrize("gate", GATES)
def test_check_names_the_base_ref_that_does_not_resolve(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(repo, capsys)
    before = _state()
    assert main([gate, "check", "src/app", "--base-ref", "nosuchref"]) == 1
    out = capsys.readouterr().out
    assert out.splitlines() == [NAMED]
    assert _state() == before


@pytest.mark.parametrize("gate", GATES)
def test_check_json_names_the_base_ref_that_does_not_resolve(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(repo, capsys)
    assert main([gate, "check", "src/app", "--base-ref", "nosuchref", "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"command", "exit", "report"}
    assert payload["exit"] == 1
    assert payload["report"] == [NAMED]


@pytest.mark.parametrize("gate", sorted(UPDATES))
def test_update_names_the_base_ref_that_does_not_resolve(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(repo, capsys)
    before = _state()
    assert main([gate, "update", "src/app", "--base-ref", "nosuchref"]) == 1
    out = capsys.readouterr().out
    assert out.splitlines() == [UPDATES[gate]]
    assert _state() == before


@pytest.mark.parametrize("gate", GATES)
def test_check_without_base_ref_still_blames_origin_main(
    gate: str,
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _adopt(repo, capsys)
    git_sandbox.run_git("update-ref", "-d", "refs/remotes/origin/main")
    assert main([gate, "check", "src/app"]) == 1
    assert capsys.readouterr().out.splitlines() == [DEFAULT]


@pytest.mark.parametrize("gate", sorted(DEFAULT_UPDATES))
def test_update_without_base_ref_still_blames_origin_main(
    gate: str,
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The default-base update message is the one main printed, word for word."""
    _adopt(repo, capsys)
    git_sandbox.run_git("update-ref", "-d", "refs/remotes/origin/main")
    before = _state()
    assert main([gate, "update", "src/app"]) == 1
    assert capsys.readouterr().out.splitlines() == [DEFAULT_UPDATES[gate]]
    assert _state() == before


@pytest.mark.parametrize("gate", GATES)
def test_a_control_character_in_the_ref_is_shown_escaped_on_one_line(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A newline in --base-ref cannot split or overwrite the failure line."""
    _adopt(repo, capsys)
    assert main([gate, "check", "src/app", "--base-ref", "bad\nref\r"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL: cannot resolve --base-ref bad\\nref\\r with an in-tree baseline present"
    ]


@pytest.mark.parametrize("gate", GATES)
def test_a_non_ascii_ref_is_shown_escaped_so_ascii_stdout_can_print_it(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A printable non-ASCII ref is escaped, not written raw to stdout."""
    _adopt(repo, capsys)
    assert main([gate, "check", "src/app", "--base-ref", "caf\u00e9"]) == 1
    out = capsys.readouterr().out
    assert out.isascii()
    assert out.splitlines() == [
        "FAIL: cannot resolve --base-ref caf\\xe9 with an in-tree baseline present"
    ]
