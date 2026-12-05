"""The repeated workflow steps are make targets, so each is one plain command."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_BASE = "0123456789abcdef0123456789abcdef01234567"
_TMP = "/outside/tmp"


def _inherited() -> set[str]:
    """Name what a surrounding make, such as `make release VERSION=X`, hands down."""
    makefile = (_ROOT / "Makefile").read_text(encoding="utf-8")
    # The variables with a default, and those a target demands with ``need``.
    defaulted = re.findall(r"^(\w+) \?=", makefile, re.M)
    demanded = re.findall(r"\$\(call need,([A-Z_]+)\)", makefile)
    own = ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL")
    return {*own, *defaulted, *demanded}


def _dry(*words: str) -> subprocess.CompletedProcess[str]:
    """Return what make would run for ``words``, running nothing."""
    inherited = _inherited()
    # Without the flag GNU make announces the directory around ``-C``.
    return subprocess.run(
        [
            "make",
            "--no-print-directory",
            "-n",
            "-C",
            str(_ROOT),
            f"GATE_TMP={_TMP}",
            *words,
        ],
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


def test_check_gates_runs_everything_but_the_suite() -> None:
    """On a loaded machine CI runs the suite; the rest is checked here."""
    run = _dry("check-gates", f"BASE={_BASE}")
    assert run.returncode == 0, run.stderr
    assert "uv run ruff check" in run.stdout
    assert "uv run pyright" in run.stdout
    line = f"oo src/oo_ratchet/ --check --base-ref {_BASE} --require-base"
    assert line in run.stdout
    assert f"goal show src/oo_ratchet/ --base-ref {_BASE}" in run.stdout
    assert "uv run pytest" not in run.stdout


def test_check_branch_warns_when_the_goal_loosened() -> None:
    run = _dry("check-branch", f"BASE={_BASE}")
    assert f"goal show src/oo_ratchet/ --base-ref {_BASE}" in run.stdout


@pytest.mark.parametrize(
    ("branch", "waived"),
    [
        ("release/v9.9.9", True),
        ("post-release/v9.9.9", True),
        ("feat/release/x", False),
    ],
)
def test_check_branch_waives_must_improve_only_where_ci_does(
    branch: str, waived: bool
) -> None:
    run = _dry("check-branch", f"BASE={_BASE}", f"BRANCH={branch}")
    assert run.returncode == 0, run.stderr
    assert ("--allow-no-improvement" in run.stdout) is waived


def test_release_clone_pulls_a_sibling_only_when_it_is_on_main() -> None:
    run = _dry("release-clone", "VERSION=9.9.9", "CLONE=/outside/clone")
    assert run.returncode == 0, run.stderr
    for sibling in ("claude-plugins", "public-website", ".github"):
        guard = f'test "$(git -C ../{sibling} branch --show-current)" = main'
        pull = f"git -C ../{sibling} pull --ff-only"
        assert 0 <= run.stdout.find(guard) < run.stdout.find(pull)


def test_help_lists_every_workflow_target() -> None:
    run = subprocess.run(
        ["make", "-C", str(_ROOT), "help"], capture_output=True, text=True, check=True
    )
    listed = {line.split()[0] for line in run.stdout.splitlines() if line[:2] == "  "}
    for target in ("update-oo", "update-coupling", "update-suppressions", "clean"):
        assert target in listed, target


def test_the_suite_leaves_the_machine_usable() -> None:
    """One test at a time: a suite on every core takes the operator's laptop."""
    run = _dry("test")
    assert run.stdout.strip().splitlines()[-1] == 'uv run pytest -m ""'


def test_wait_quiet_waits_for_the_load_to_drop() -> None:
    run = _dry("wait-quiet", "MAX_LOAD=7")
    assert run.returncode == 0, run.stderr
    assert "tests/waits.py quiet 7" in run.stdout


def test_update_branch_rewrites_baselines_against_the_merge_base() -> None:
    run = _dry("update-branch", f"BASE={_BASE}")
    assert run.returncode == 0, run.stderr
    for gate in ("oo", "coupling"):
        line = f"{gate} src/oo_ratchet/ --update --base-ref {_BASE} --require-base"
        assert line in run.stdout


def test_release_clone_pulls_main_by_name() -> None:
    run = _dry("release-clone", "VERSION=9.9.9", "CLONE=/outside/clone")
    guard = 'test "$(git -C "/outside/clone" branch --show-current)" = main'
    assert guard in run.stdout
    assert 'git -C "/outside/clone" pull --ff-only origin main' in run.stdout
    assert "git -C ../claude-plugins pull --ff-only origin main" in run.stdout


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
    command = f'TMPDIR="{_TMP}" nice punt release 9.9.9 --path "/outside/clone"'
    assert f"{command} {tail}".strip() in run.stdout


@pytest.mark.parametrize(
    "words", [("release",), ("release-resume", "VERSION=9.9.9"), ("pr-wait",)]
)
def test_a_target_missing_its_argument_fails(words: tuple[str, ...]) -> None:
    run = _dry(*words)
    assert run.returncode != 0
    assert "is required" in run.stderr


def test_the_callers_variables_do_not_reach_the_dry_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``make release VERSION=X`` runs the suite with ``VERSION`` in its environment."""
    runs = (
        ("release",),
        ("release-dry", "VERSION=9.9.9"),
        ("release-resume", "VERSION=9.9.9"),
        ("pr-wait",),
        ("review",),
        ("wait-quiet",),
        ("check-branch", f"BASE={_BASE}"),
        ("check-design",),
        ("check-goal",),
        ("check-oo",),
        ("check-coupling",),
        ("check-suppressions",),
        ("check-layers",),
        ("update-layers",),
    )

    def outcomes() -> list[tuple[int, str, str]]:
        done = [_dry(*words) for words in runs]
        return [(run.returncode, run.stdout, run.stderr) for run in done]

    alone = outcomes()
    names = "VERSION FROM PR BASE BRANCH CLONE MAX_LOAD OO_BASE COUPLING_BASE "
    names += "SUPPRESSION_BASE LAYERS_BASE LAYERS_UPDATE DESIGN_BASE GOAL_BASE"
    for name in names.split():
        monkeypatch.setenv(name, "release/leaked")
    assert outcomes() == alone


def test_pr_wait_watches_one_pull_request() -> None:
    run = _dry("pr-wait", "PR=7")
    assert run.returncode == 0, run.stderr
    assert "tests/waits.py checks 7" in run.stdout
