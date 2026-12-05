"""The repeated workflow steps are make targets, so each is one plain command."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_BASE = "0123456789abcdef0123456789abcdef01234567"
_TMP = "/outside/tmp"


def _dry(*words: str) -> subprocess.CompletedProcess[str]:
    """Return what make would run for ``words``, running nothing."""
    # A surrounding `make check` hands its own variables down through these.
    inherited = ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL")
    return subprocess.run(
        ["make", "-n", "-C", str(_ROOT), f"GATE_TMP={_TMP}", *words],
        capture_output=True,
        text=True,
        check=False,
        env={k: v for k, v in os.environ.items() if k not in inherited},
    )


def test_check_branch_runs_every_gate_against_the_merge_base() -> None:
    run = _dry("check-branch", f"BASE={_BASE}")
    assert run.returncode == 0, run.stderr
    for gate in ("oo", "coupling", "suppressions", "layers"):
        line = f"{gate} src/oo_ratchet/ --check --base-ref {_BASE} --require-base"
        assert line in run.stdout
    assert f"design src/oo_ratchet/ --base-ref {_BASE} --enforce" in run.stdout
    assert f'TMPDIR="{_TMP}" nice ' in run.stdout


def test_review_compares_with_the_merge_base() -> None:
    run = _dry("review", f"BASE={_BASE}")
    assert run.returncode == 0, run.stderr
    assert f"uv run qodo review --base {_BASE}" in run.stdout


@pytest.mark.parametrize(
    ("words", "tail"),
    [
        (("release-dry",), "--dry-run"),
        (("release",), ""),
        (("release-resume", "FROM=release-pr"), "--resume-from release-pr"),
    ],
)
def test_a_release_target_needs_no_wrapper(words: tuple[str, ...], tail: str) -> None:
    run = _dry(*words, "VERSION=9.9.9", "CLONE=/outside/clone")
    assert run.returncode == 0, run.stderr
    command = f'TMPDIR="{_TMP}" punt release 9.9.9 --path "/outside/clone"'
    assert f"{command} {tail}".strip() in run.stdout


@pytest.mark.parametrize(
    "words", [("release",), ("release-resume", "VERSION=9.9.9"), ("pr-wait",)]
)
def test_a_target_missing_its_argument_fails(words: tuple[str, ...]) -> None:
    run = _dry(*words)
    assert run.returncode != 0
    assert "is required" in run.stderr


def test_pr_wait_watches_one_pull_request() -> None:
    run = _dry("pr-wait", "PR=7")
    assert run.returncode == 0, run.stderr
    assert "gh pr checks 7 --watch" in run.stdout
