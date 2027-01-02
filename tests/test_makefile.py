"""The repeated workflow steps are make targets, so each is one plain command."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.programs import program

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
    env = {k: v for k, v in os.environ.items() if k not in inherited}
    # Without the flag GNU make announces the directory around ``-C``.
    return subprocess.run(
        [
            program("make", env),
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
        env=env,
    )


def _git(cwd: Path, *words: str, env: dict[str, str]) -> str:
    who = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
    done = subprocess.run(
        [program("git", env), *who, "-c", "commit.gpgsign=false", *words],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    return done.stdout.strip()


def _released(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """Return a repository standing in for origin, and the environment naming it."""
    url = subprocess.run(
        [program("git"), "config", "--get", "remote.origin.url"],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    source = tmp_path / "source"
    env = {k: v for k, v in os.environ.items() if k not in _inherited()}
    env |= {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{source}.insteadOf",
        "GIT_CONFIG_VALUE_0": url,
    }
    _repository(source, "released", env=env)
    return source, env


def _repository(path: Path, name: str, *, env: dict[str, str]) -> None:
    path.mkdir()
    _git(path, "init", "-q", "-b", "main", env=env)
    (path / name).write_text(name, encoding="utf-8")
    _git(path, "add", ".", env=env)
    _git(path, "commit", "-qm", name, env=env)


def _release_clone(clone: Path, env: dict[str, str]) -> None:
    words = ["release-clone", "VERSION=9.9.9", f"CLONE={clone}", "SIBLINGS="]
    done = subprocess.run(
        [program("make", env), "-C", str(_ROOT), *words],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert done.returncode == 0, done.stdout + done.stderr


def test_release_clone_clones_into_an_empty_directory_inside_another_repository(
    tmp_path: Path,
) -> None:
    """An empty folder at CLONE must not make the target pull the repository above."""
    _, env = _released(tmp_path)
    parent = tmp_path / "parent"
    _repository(parent, "unrelated", env=env)
    _git(parent, "remote", "add", "origin", str(parent), env=env)
    clone = parent / "clone"
    clone.mkdir()

    _release_clone(clone, env)

    assert (clone / "released").is_file()
    assert (clone / ".git").is_dir()


def test_release_clone_reuses_a_checkout_whose_git_entry_is_a_file(
    tmp_path: Path,
) -> None:
    source, env = _released(tmp_path)
    clone, store = tmp_path / "clone", tmp_path / "store"
    split = f"--separate-git-dir={store}"
    _git(tmp_path, "clone", "-q", split, str(source), str(clone), env=env)

    _release_clone(clone, env)

    assert (clone / ".git").is_file()


def test_check_branch_runs_every_gate_against_the_merge_base() -> None:
    run = _dry("check-branch", f"BASE={_BASE}")
    assert run.returncode == 0, run.stderr
    for gate in ("oo", "coupling", "suppressions", "layers"):
        line = f"{gate} check src/oo_ratchet/ --base-ref {_BASE} --require-base"
        assert line in run.stdout
    assert f"design check src/oo_ratchet/ --base-ref {_BASE}" in run.stdout
    assert f'TMPDIR="{_TMP}" nice ' in run.stdout


def test_check_gates_runs_everything_but_the_suite() -> None:
    """On a loaded machine CI runs the suite; the rest is checked here."""
    run = _dry("check-gates", f"BASE={_BASE}")
    assert run.returncode == 0, run.stderr
    assert "uv run ruff check" in run.stdout
    assert "uv run pyright" in run.stdout
    line = f"oo check src/oo_ratchet/ --base-ref {_BASE} --require-base"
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
    branch: str, *, waived: bool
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
        [program("make"), "-C", str(_ROOT), "help"],
        capture_output=True,
        text=True,
        check=True,
    )
    listed = {line.split()[0] for line in run.stdout.splitlines() if line[:2] == "  "}
    for target in ("update-oo", "update-coupling", "update-suppressions", "clean"):
        assert target in listed, target


def test_the_suite_leaves_the_machine_usable() -> None:
    """One test at a time: a suite on every core takes the operator's laptop."""
    run = _dry("test")
    assert run.stdout.strip().splitlines()[-1] == 'uv run pytest -m ""'


def test_the_scratch_folder_is_swept_of_day_old_entries(private_home: Path) -> None:
    """Runs that failed or were killed leave their output; nobody deletes it by hand."""
    scratch = private_home / ".cache/punt-oo-ratchet/tmp"
    old, new = scratch / "old-run", scratch / "new-run"
    for folder in (old, new):
        (folder / "nested").mkdir(parents=True)
    two_days_ago = time.time() - 2 * 24 * 60 * 60
    os.utime(old, (two_days_ago, two_days_ago))

    done = subprocess.run(
        [program("make"), "-C", str(_ROOT), "scratch"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert [entry.name for entry in scratch.iterdir()] == ["new-run"]


@pytest.mark.parametrize("below", ["mine", "mine/deeper/still"])
def test_a_day_old_gate_tmp_inside_the_scratch_folder_keeps_its_content(
    private_home: Path, below: str
) -> None:
    scratch = private_home / ".cache/punt-oo-ratchet/tmp"
    chosen, other = scratch / below, scratch / "old-run"
    chosen.mkdir(parents=True)
    other.mkdir()
    (chosen / "kept.txt").write_text("mine\n")
    two_days_ago = time.time() - 2 * 24 * 60 * 60
    for folder in (scratch / "mine", other):
        os.utime(folder, (two_days_ago, two_days_ago))

    done = subprocess.run(
        [program("make"), "-C", str(_ROOT), "scratch", f"GATE_TMP={chosen}"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert (chosen / "kept.txt").read_text() == "mine\n"
    assert not other.exists()


@pytest.mark.parametrize(
    "words",
    [
        ("check-branch",),
        ("check-gates",),
        ("update-branch",),
        ("release", "VERSION=9.9.9", "CLONE=/outside/clone"),
    ],
)
def test_the_sweep_never_touches_another_gate_tmp(words: tuple[str, ...]) -> None:
    """``GATE_TMP=/tmp`` must not empty ``/tmp``."""
    run = _dry(*words, f"BASE={_BASE}")
    assert run.returncode == 0, run.stderr
    sweeps = [line for line in run.stdout.splitlines() if line.startswith("find ")]
    assert len(sweeps) == 1
    assert "/.cache/punt-oo-ratchet/tmp" in sweeps[0]
    assert _TMP not in sweeps[0]


def test_wait_quiet_waits_for_the_load_to_drop() -> None:
    run = _dry("wait-quiet", "MAX_LOAD=7")
    assert run.returncode == 0, run.stderr
    assert "tests/waits.py quiet 7" in run.stdout


def test_update_branch_rewrites_baselines_against_the_merge_base() -> None:
    run = _dry("update-branch", f"BASE={_BASE}")
    assert run.returncode == 0, run.stderr
    for gate in ("oo", "coupling"):
        line = f"{gate} update src/oo_ratchet/ --base-ref {_BASE} --require-base"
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
    command = f'TMPDIR="{_TMP}" nice punt release run 9.9.9 --path "/outside/clone"'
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


def test_check_comments_scans_src_for_tracker_references() -> None:
    run = _dry("check-comments")
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "uv run python tests/comment_gate.py src"


def test_check_docstrings_runs_the_pydoclint_argument_gate_on_src() -> None:
    run = _dry("check-docstrings")
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "uv run python tests/docstring_gate.py src"


def test_lint_runs_the_docstring_rules_and_both_gates() -> None:
    run = _dry("lint")
    assert run.returncode == 0, run.stderr
    commands = run.stdout.strip().splitlines()
    assert "uv run python tests/comment_gate.py src" in commands
    assert "uv run python tests/docstring_gate.py src" in commands
    assert "uv run ruff check src --select D,D401 --ignore D105,D107,D417" in commands


def test_the_docstring_targets_are_listed_by_help() -> None:
    run = subprocess.run(
        [program("make"), "-C", str(_ROOT), "help"],
        capture_output=True,
        text=True,
        check=True,
    )
    listed = {line.split()[0] for line in run.stdout.splitlines() if line[:2] == "  "}
    assert {"check-comments", "check-docstrings"} <= listed


def test_pr_wait_watches_one_pull_request() -> None:
    run = _dry("pr-wait", "PR=7")
    assert run.returncode == 0, run.stderr
    assert "tests/waits.py checks 7" in run.stdout


def test_build_starts_clean_and_checks_the_wheel_with_twine() -> None:
    """PL-DI-3: ``make build`` validates what it built before anyone ships it."""
    run = _dry("build")
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip().splitlines() == [
        "rm -rf dist/",
        "uv build",
        "uvx --no-build --from twine==7.0.0 twine check dist/*",
    ]


def test_depot_builds_then_copies_the_wheel_to_the_workspace_depot() -> None:
    """PL-DI-6: the wheel lands in the workspace's ``.depot/``.

    The workspace is the directory holding the main checkout, the first entry
    of ``git worktree list``, so a worktree under ``.claude/worktrees`` copies
    to the same place the main checkout does.
    """
    run = _dry("depot")
    assert run.returncode == 0, run.stderr
    commands = run.stdout.strip().splitlines()
    listed = subprocess.run(
        [program("git"), "-C", str(_ROOT), "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()[0]
    depot = Path(listed.removeprefix("worktree ")).parent / ".depot"
    assert commands[:3] == [
        "rm -rf dist/",
        "uv build",
        "uvx --no-build --from twine==7.0.0 twine check dist/*",
    ]
    assert f'mkdir -p "{depot}"' in commands
    assert f'cp dist/*.whl "{depot}/"' in commands


def _depot_seen_from(checkout: Path, env: dict[str, str]) -> list[str]:
    """Return what ``make -n depot`` runs with this Makefile in ``checkout``."""
    run = subprocess.run(
        [
            program("make", env),
            "--no-print-directory",
            "-n",
            "-f",
            str(_ROOT / "Makefile"),
            "-C",
            str(checkout),
            "depot",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert run.returncode == 0, run.stderr
    return run.stdout.strip().splitlines()


_GIT_2_30 = """\
import os
import sys

real = {real!r}
args = sys.argv[1:]
if "rev-parse" in args:
    at = args.index("rev-parse") + 1
    # git 2.30 has no --path-format: rev-parse echoes it to stdout as a word.
    while at < len(args) and args[at].startswith("--path-format"):
        print(args.pop(at), flush=True)
os.execv(real, [real, *args])
"""


def _old_git(directory: Path, env: dict[str, str]) -> dict[str, str]:
    """Return ``env`` with a ``git`` first on PATH that acts as git 2.30 does."""
    directory.mkdir()
    shim = directory / "git"
    real = program("git", env)
    shim.write_text(f"#!{sys.executable}\n" + _GIT_2_30.format(real=real))
    shim.chmod(0o755)
    return {**env, "PATH": f"{directory}{os.pathsep}{env.get('PATH', os.defpath)}"}


@pytest.mark.parametrize("old_git", [False, True], ids=["git", "git-2.30"])
def test_depot_is_beside_the_main_checkout_in_every_layout(
    tmp_path: Path, *, old_git: bool
) -> None:
    """A main checkout, its linked worktree and a separate git dir.

    With ``git clone --separate-git-dir`` git's common directory is the
    metadata store, not the checkout, so the depot follows the checkout. Each
    workspace name holds a space, so the path must stay one quoted word. The
    ``git-2.30`` case runs make under a git that does not know
    ``--path-format``, the oldest git the Makefile supports.
    """
    env = {k: v for k, v in os.environ.items() if k not in _inherited()}
    root = tmp_path.resolve()
    make_env = _old_git(root / "old-git", env) if old_git else env
    workspace = root / "work space"
    workspace.mkdir()
    main = workspace / "main"
    _repository(main, "base", env=env)
    linked = main / ".claude" / "worktrees" / "w"
    _git(main, "worktree", "add", "-q", str(linked), env=env)
    other = root / "other space"
    other.mkdir()
    meta = root / "meta"
    meta.mkdir()
    split = other / "split"
    _git(
        root,
        "init",
        "-q",
        f"--separate-git-dir={meta / 'split.git'}",
        str(split),
        env=env,
    )
    for checkout, holder in ((main, workspace), (linked, workspace), (split, other)):
        commands = _depot_seen_from(checkout, make_env)
        assert f'mkdir -p "{holder}/.depot"' in commands, checkout
        assert f'cp dist/*.whl "{holder}/.depot/"' in commands, checkout
    # A linked worktree of a separate-git-dir clone: git names only the
    # metadata store, never the main checkout, so depot refuses.
    _git(split, "commit", "-q", "--allow-empty", "-m", "base", env=env)
    split_linked = root / "split-linked"
    _git(split, "worktree", "add", "-q", str(split_linked), env=env)
    run = subprocess.run(
        [
            program("make", make_env),
            "--no-print-directory",
            "-n",
            "-f",
            str(_ROOT / "Makefile"),
            "-C",
            str(split_linked),
            "depot",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=make_env,
    )
    assert run.returncode != 0
    assert "not inside a git checkout whose main checkout git can name" in run.stderr
    assert ".depot" not in run.stdout


def test_a_main_checkout_at_the_root_puts_the_depot_at_slash_depot() -> None:
    """A checkout at ``/repo`` has the workspace ``/``; that is not a failure.

    No test can create ``/repo``, so the main checkout is given directly and
    the parent computation is what runs.
    """
    cases = (
        ("/repo", "/.depot"),
        ("/a b/main", "/a b/.depot"),
        ("/it's/m", "/it's/.depot"),
    )
    for main, depot in cases:
        run = _dry("depot", f"MAIN_CHECKOUT={main}")
        assert run.returncode == 0, run.stderr
        commands = run.stdout.strip().splitlines()
        assert f'mkdir -p "{depot}"' in commands, main
        assert f'cp dist/*.whl "{depot}/"' in commands, main


def test_an_unnamed_main_checkout_is_refused_unless_depot_is_given() -> None:
    refused = _dry("depot", "MAIN_CHECKOUT=")
    assert refused.returncode != 0
    assert "not inside a git checkout whose main checkout git can name" in (
        refused.stderr
    )
    given = _dry("depot", "MAIN_CHECKOUT=", "DEPOT=/tmp/given")
    assert given.returncode == 0, given.stderr
    assert 'mkdir -p "/tmp/given"' in given.stdout.splitlines()


def test_depot_outside_a_git_checkout_stops_before_writing(tmp_path: Path) -> None:
    """No checkout (an unpacked sdist) has no workspace; never copy to ``/.depot``."""
    env = {k: v for k, v in os.environ.items() if k not in _inherited()}
    env["GIT_CEILING_DIRECTORIES"] = str(tmp_path.resolve())
    bare = tmp_path / "unpacked"
    bare.mkdir()
    run = subprocess.run(
        [
            program("make", env),
            "--no-print-directory",
            "-n",
            "-f",
            str(_ROOT / "Makefile"),
            "-C",
            str(bare),
            "depot",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert run.returncode != 0
    assert "not inside a git checkout" in run.stderr
    assert "/.depot" not in run.stdout


def test_depot_takes_a_destination_with_a_space() -> None:
    run = _dry("depot", "DEPOT=/tmp/a depot")
    assert run.returncode == 0, run.stderr
    commands = run.stdout.strip().splitlines()
    assert 'mkdir -p "/tmp/a depot"' in commands
    assert 'cp dist/*.whl "/tmp/a depot/"' in commands


def test_build_and_depot_are_listed_by_help() -> None:
    run = subprocess.run(
        [program("make"), "-C", str(_ROOT), "help"],
        capture_output=True,
        text=True,
        check=True,
    )
    listed = {line.split()[0] for line in run.stdout.splitlines() if line[:2] == "  "}
    assert {"build", "depot"} <= listed


def test_check_wheel_smoke_tests_the_wheel_it_built_not_the_source_tree() -> None:
    plan = _dry("check-wheel").stdout
    assert "uv build" in plan
    assert "dist/*.whl" in plan
    assert "--require-hashes" in plan
    # Its own interpreter, isolated from the caller's Python settings.
    smoke = ".tmp/wheel-venv/bin/python -I tests/smoke_installed.py"
    assert f"{smoke} .tmp/wheel-venv/bin/oo-ratchet" in plan
