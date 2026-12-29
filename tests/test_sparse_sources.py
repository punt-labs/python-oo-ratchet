"""Source files a sparse checkout leaves off the disk are still measured."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.adapters import gitrepo
from oo_ratchet.core.adapters.basescores import BaseScores
from oo_ratchet.core.adapters.ootree import OoTree
from oo_ratchet.oo.tree import Scorer
from tests.conftest import GitSandbox
from tests.programs import program

pytestmark = pytest.mark.slow

FUTURE = "from __future__ import annotations\n\n\n"
CLEAN = FUTURE + "X = 1\n"
NOISY = FUTURE + "A = 1  # noqa\nB = 2  # noqa\n"
WORSE = (
    FUTURE
    + "class Big:\n    def __init__(self, a, b, c, d, e, f):\n        self.a = a\n"
)
HIDDEN = "src/pkg/other/a.py"
SEEN = "src/pkg/a.py"
_TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", re.MULTILINE)


class Cli:
    """Run the CLI in a sandbox, keeping the output for the assert message."""

    _sandbox: GitSandbox
    _capsys: pytest.CaptureFixture[str]

    def __new__(cls, sandbox: GitSandbox, capsys: pytest.CaptureFixture[str]) -> Cli:
        self = super().__new__(cls)
        self._sandbox, self._capsys = sandbox, capsys
        return self

    def __call__(self, *args: str) -> tuple[int, str]:
        self._capsys.readouterr()
        code = dispatch(list(args))
        out = self._capsys.readouterr()
        # Two runs are compared, so a warning loses the time it was written.
        return code, _TIMESTAMP.sub("", out.out + out.err)


@pytest.fixture
def cli(
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Cli:
    monkeypatch.chdir(git_sandbox.root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    return Cli(git_sandbox, capsys)


def _package(sandbox: GitSandbox, hidden: str) -> None:
    sandbox.write("src/pkg/__init__.py", FUTURE)
    sandbox.write(SEEN, CLEAN)
    sandbox.write("src/pkg/other/__init__.py", FUTURE)
    sandbox.write(HIDDEN, hidden)


def _hide(sandbox: GitSandbox, directory: str = "src/pkg/other") -> None:
    sandbox.run_git("sparse-checkout", "set", "--no-cone", "/*", f"!/{directory}/")
    assert not (sandbox.root / directory).exists()


@pytest.mark.parametrize("cookie", ["", "# -*- coding: latin-1 -*-\n"])
def test_suppressions_count_a_file_left_off_the_disk(
    cli: Cli, git_sandbox: GitSandbox, cookie: str
) -> None:
    _package(git_sandbox, cookie + NOISY)
    base = git_sandbox.commit("base")
    _hide(git_sandbox)
    git_sandbox.write(SEEN, NOISY)
    code, out = cli("suppressions", "check", "src/pkg", "--base-ref", base)
    assert code == 1, out
    assert "increased by 2" in out


def test_suppressions_count_a_whole_hidden_portion_of_a_globbed_namespace(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    git_sandbox.write(
        "pyproject.toml",
        '[tool.oo-ratchet]\nnamespace = "ns"\nroots = ["parts/*/ns"]\n',
    )
    git_sandbox.write("parts/one/ns/a.py", CLEAN)
    git_sandbox.write("parts/two/ns/b.py", NOISY)
    base = git_sandbox.commit("base")
    _hide(git_sandbox, "parts/two")
    git_sandbox.write("parts/one/ns/a.py", NOISY)
    code, out = cli("suppressions", "check", "--base-ref", base)
    assert code == 1, out
    assert "increased by 2" in out


@pytest.mark.parametrize("gate", ["oo", "coupling"])
def test_update_keeps_the_rows_of_files_left_off_the_disk(
    cli: Cli, git_sandbox: GitSandbox, gate: str
) -> None:
    _package(git_sandbox, CLEAN)
    assert cli(gate, "rebaseline", "src/pkg", "--reason", "adopt")[0] == 0
    base = git_sandbox.commit("base")
    _hide(git_sandbox)
    git_sandbox.write(SEEN, CLEAN + "Y = 2\n")
    code, out = cli(gate, "update", "src/pkg", "--base-ref", base)
    baseline = git_sandbox.root / f".punt-labs/oo-ratchet/{gate}-baseline.json"
    assert HIDDEN in baseline.read_text(), out
    assert "files removed:  0" in out, (code, out)


def test_oo_check_judges_a_committed_regression_left_off_the_disk(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    _package(git_sandbox, CLEAN)
    assert cli("oo", "rebaseline", "src/pkg", "--reason", "adopt")[0] == 0
    base = git_sandbox.commit("base")
    git_sandbox.write(HIDDEN, WORSE)
    git_sandbox.commit("worse")
    _hide(git_sandbox)
    code, out = cli("oo", "check", "src/pkg", "--base-ref", base)
    assert code == 1, out
    assert f"{HIDDEN}: max_params" in out


def test_layers_check_finds_a_forbidden_import_left_off_the_disk(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    git_sandbox.write(
        "pyproject.toml",
        '[tool.oo-ratchet.layers]\ndomain = ["pkg.core", "pkg.other", "pkg.other.*"]\n'
        'application = []\nadapters = ["pkg.a"]\nentry = ["pkg"]\n',
    )
    _package(git_sandbox, CLEAN)
    git_sandbox.write("src/pkg/core.py", CLEAN)
    assert cli("layers", "update", "src/pkg")[0] == 0
    base = git_sandbox.commit("base")
    git_sandbox.write(HIDDEN, FUTURE + "from pkg.a import X\n\nY = X\n")
    git_sandbox.commit("edge")
    _hide(git_sandbox)
    code, out = cli("layers", "check", "src/pkg", "--base-ref", base)
    assert code == 1, out
    assert "pkg.other.a -> pkg.a" in out


def test_design_check_reports_a_committed_finding_left_off_the_disk(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    _package(git_sandbox, CLEAN)
    base = git_sandbox.commit("base")
    git_sandbox.write(
        HIDDEN, FUTURE + "class Base:\n    pass\n\n\nclass Sub(Base):\n    pass\n"
    )
    git_sandbox.commit("finding")
    _hide(git_sandbox)
    code, out = cli("design", "check", "src/pkg", "--base-ref", base)
    assert code == 1, out
    assert "empty-subclass" in out


def test_goal_show_measures_a_file_left_off_the_disk(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    git_sandbox.write(
        "pyproject.toml", "[tool.oo-ratchet.goal.suppressions]\nallow = 0\n"
    )
    _package(git_sandbox, NOISY)
    git_sandbox.commit("base")
    full = cli("goal", "show", "src/pkg")
    _hide(git_sandbox)
    assert cli("goal", "show", "src/pkg") == full


def test_a_hidden_file_unreadable_at_the_base_is_an_unparsed_one(
    git_sandbox: GitSandbox,
) -> None:
    _package(git_sandbox, CLEAN)
    Path(git_sandbox.root, HIDDEN).write_bytes(b"X = '\xff'\n")
    base = git_sandbox.commit("unreadable")
    _hide(git_sandbox)
    scorer = BaseScores(
        git_sandbox.root,
        git_sandbox.root / "src/pkg",
        lambda source, top: OoTree.scored(Scorer(source, top), ("module_size",)),
    )
    assert scorer.scores_at(base).parse_errors == {HIDDEN}


@pytest.mark.parametrize("gate", ["oo", "coupling"])
@pytest.mark.parametrize("hidden", ["src/pkg/other", "src/pkg/__init__.py"])
def test_a_sparse_scan_scores_what_a_full_one_does(
    cli: Cli, git_sandbox: GitSandbox, gate: str, hidden: str
) -> None:
    _package(git_sandbox, FUTURE + "from pkg import a\n\nY = a.X\n")
    git_sandbox.write(SEEN, FUTURE + "from pkg.other import a\n\nX = a\n")
    git_sandbox.commit("base")
    assert cli(gate, "rebaseline", "src/pkg", "--reason", "adopt")[0] == 0
    baseline = git_sandbox.root / f".punt-labs/oo-ratchet/{gate}-baseline.json"
    full = baseline.read_text()
    git_sandbox.run_git("sparse-checkout", "set", "--no-cone", "/*", f"!/{hidden}")
    assert not (git_sandbox.root / hidden).exists()
    code, out = cli(gate, "rebaseline", "src/pkg", "--reason", "again")
    assert (code, baseline.read_text()) == (0, full), out


def test_oo_check_judges_a_hidden_portion_of_a_globbed_namespace(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    git_sandbox.write(
        "pyproject.toml",
        '[tool.oo-ratchet]\nnamespace = "ns"\nroots = ["parts/*/ns"]\n',
    )
    git_sandbox.write("parts/one/ns/a.py", CLEAN)
    git_sandbox.write("parts/two/ns/b.py", CLEAN)
    assert cli("oo", "rebaseline", "--reason", "adopt")[0] == 0
    base = git_sandbox.commit("base")
    git_sandbox.write("parts/two/ns/b.py", WORSE)
    git_sandbox.commit("worse")
    _hide(git_sandbox, "parts/two")
    code, out = cli("oo", "check", "--base-ref", base)
    assert code == 1, out
    assert "parts/two/ns/b.py: max_params" in out


def test_goal_show_accepts_a_review_of_a_file_left_off_the_disk(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    git_sandbox.write(
        "pyproject.toml",
        "[tool.oo-ratchet.goal.design-advisory]\nallow = 0\n"
        'reviewed = [{ rule = "feature-envy", path = "src/pkg/other/a.py", '
        'symbol = "f", reason = "fine" }]\n',
    )
    _package(git_sandbox, CLEAN)
    git_sandbox.commit("base")
    full = cli("goal", "show", "src/pkg")
    _hide(git_sandbox)
    assert cli("goal", "show", "src/pkg") == full


def test_goal_show_measures_a_hidden_portion_of_a_globbed_namespace(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    git_sandbox.write(
        "pyproject.toml",
        '[tool.oo-ratchet]\nnamespace = "ns"\nroots = ["parts/*/ns"]\n'
        "[tool.oo-ratchet.goal.suppressions]\nallow = 0\n",
    )
    git_sandbox.write("parts/one/ns/a.py", CLEAN)
    git_sandbox.write("parts/two/ns/b.py", NOISY)
    git_sandbox.commit("base")
    full = cli("goal", "show")
    _hide(git_sandbox, "parts/two")
    assert cli("goal", "show") == full


@pytest.mark.parametrize(
    "layout", [("--index-version", "4"), ("--split-index",)], ids=["v4", "split"]
)
def test_every_index_layout_names_the_files_left_out(
    cli: Cli, git_sandbox: GitSandbox, layout: tuple[str, ...]
) -> None:
    _package(git_sandbox, NOISY)
    base = git_sandbox.commit("base")
    git_sandbox.run_git("update-index", *layout)
    _hide(git_sandbox)
    git_sandbox.write(SEEN, NOISY)
    code, out = cli("suppressions", "check", "src/pkg", "--base-ref", base)
    assert code == 1, out
    assert "increased by 2" in out


def test_an_edited_skip_worktree_file_on_disk_is_read_from_disk(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    _package(git_sandbox, CLEAN)
    base = git_sandbox.commit("base")
    git_sandbox.run_git("update-index", "--skip-worktree", HIDDEN)
    Path(git_sandbox.root, HIDDEN).write_text(NOISY)
    code, out = cli("suppressions", "check", "src/pkg", "--base-ref", base)
    assert code == 1, out
    assert "increased by 2" in out


SUBCLASS = FUTURE + "class Base:\n    pass\n\n\nclass Sub(Base):\n    pass\n"


def _commit_under_hook(
    sandbox: GitSandbox, gate: str, base: str, shape: str, staged: str = ""
) -> subprocess.CompletedProcess[str]:
    """Commit a harmless edit while a real pre-commit hook runs ``gate check``."""
    hook = sandbox.root / ".git/hooks/pre-commit"
    hook.parent.mkdir(exist_ok=True)
    command = f"{sys.executable} -m oo_ratchet {gate} check src/pkg --base-ref {base}"
    hook.write_text(f"#!/bin/sh\nexec {command}\n")
    hook.chmod(0o755)
    where = sandbox.root
    if shape == "linked-worktree":
        where = sandbox.root.parent / f"{sandbox.root.name}-linked"
        sandbox.run_git("worktree", "add", "-q", "--detach", str(where))
    git = [program("git"), "-C", str(where)]
    hide = ["sparse-checkout", "set", "--no-cone", "/*", "!/src/pkg/other/"]
    subprocess.run([*git, *hide], check=True)
    assert not (where / HIDDEN).exists()
    if staged:
        _stage_hidden(git, sandbox.write("staged.txt", staged))
    (where / SEEN).write_text(CLEAN + "Y = 2\n")
    args = {"all": ["-a"], "one-file": ["--", SEEN]}.get(shape, [])
    if not args:
        subprocess.run([*git, "add", SEEN], check=True)
    return subprocess.run(
        [*git, "commit", "-m", "edit", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _stage_hidden(git: list[str], text: Path) -> None:
    """Stage ``text`` as the hidden file, which stays off the disk."""
    stored = subprocess.run(
        [*git, "hash-object", "-w", str(text)],
        capture_output=True,
        text=True,
        check=True,
    )
    entry = f"100644,{stored.stdout.strip()},{HIDDEN}"
    subprocess.run([*git, "update-index", "--cacheinfo", entry], check=True)
    subprocess.run([*git, "update-index", "--skip-worktree", HIDDEN], check=True)


SHAPES = ["plain", "all", "one-file", "linked-worktree"]


@pytest.mark.parametrize("version", [None, "4"], ids=["default", "v4"])
@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("found", [HIDDEN, "src/pkg/other/new.py"], ids=["edit", "add"])
def test_design_check_in_a_hook_sees_a_hidden_finding_as_added(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    shape: str,
    version: str | None,
    found: str,
) -> None:
    if version:
        monkeypatch.setenv("GIT_INDEX_VERSION", version)
    _package(git_sandbox, CLEAN)
    base = git_sandbox.commit("base")
    git_sandbox.write(found, SUBCLASS)
    git_sandbox.commit("finding")
    done = _commit_under_hook(git_sandbox, "design", base, shape)
    assert done.returncode != 0, done.stdout + done.stderr
    assert "added gate-capable finding(s)" in done.stderr, done.stderr


@pytest.mark.parametrize("shape", SHAPES)
def test_oo_check_in_a_hook_scores_a_hidden_file_with_no_base_row(
    cli: Cli, git_sandbox: GitSandbox, shape: str
) -> None:
    _package(git_sandbox, CLEAN)
    assert cli("oo", "rebaseline", "src/pkg", "--reason", "adopt")[0] == 0
    baseline = git_sandbox.root / ".punt-labs/oo-ratchet/oo-baseline.json"
    rows = json.loads(baseline.read_text())
    del rows[HIDDEN]
    baseline.write_text(json.dumps(rows))
    base = git_sandbox.commit("base")
    git_sandbox.write(HIDDEN, WORSE)
    git_sandbox.commit("worse")
    done = _commit_under_hook(git_sandbox, "oo", base, shape)
    assert done.returncode != 0, done.stdout + done.stderr
    assert f"{HIDDEN}: max_params" in done.stdout + done.stderr, done.stdout


@pytest.mark.parametrize("name", ['[project]\nname = "pkg"\n', ""])
def test_a_hidden_package_is_not_passed_over_by_discovery(
    cli: Cli, git_sandbox: GitSandbox, name: str
) -> None:
    git_sandbox.write("pyproject.toml", name)
    _package(git_sandbox, CLEAN)
    git_sandbox.write("src/tools/__init__.py", FUTURE)
    base = git_sandbox.commit("base")
    git_sandbox.write(HIDDEN, NOISY)
    git_sandbox.commit("noisy")
    args = ("suppressions", "check", "--base-ref", base)
    full = cli(*args)
    assert full[0] == (1 if name else 2), full[1]
    _hide(git_sandbox, "src/pkg")
    assert cli(*args) == full


def test_a_nested_source_is_refused_when_the_package_above_is_hidden(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    _package(git_sandbox, CLEAN)
    git_sandbox.commit("base")
    args = ("coupling", "rebaseline", "src/pkg/other", "--reason", "adopt")
    full = cli(*args)
    assert full[0] == 2, full[1]
    git_sandbox.run_git(
        "sparse-checkout", "set", "--no-cone", "/*", "!/src/pkg/__init__.py"
    )
    assert not (git_sandbox.root / "src/pkg/__init__.py").exists()
    code, out = cli(*args)
    assert code == 2, out
    assert "part of a package" in out


@pytest.mark.parametrize("gate", ["suppressions", "oo"])
def test_a_named_source_left_off_the_disk_is_measured(
    cli: Cli, git_sandbox: GitSandbox, gate: str
) -> None:
    _package(git_sandbox, NOISY)
    base = git_sandbox.commit("base")
    args = (gate, "check", "src/pkg/other", "--base-ref", base)
    full = cli(*args)
    _hide(git_sandbox)
    assert cli(*args) == full


def test_the_index_is_listed_once_for_a_run(
    cli: Cli, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    _package(git_sandbox, CLEAN)
    for number in range(5):
        git_sandbox.write(f"src/pkg/other/m{number}.py", CLEAN)
    base = git_sandbox.commit("base")
    _hide(git_sandbox)
    listings: list[list[str]] = []
    real = gitrepo.git_output

    def counted(root: Path, args: list[str]) -> bytes:
        if "--stage" in args:
            listings.append(args)
        return real(root, args)

    monkeypatch.setattr("oo_ratchet.core.adapters.snapshot.git_output", counted)
    code, out = cli("suppressions", "check", "src/pkg", "--base-ref", base)
    assert (code, len(listings)) == (0, 1), out


@pytest.mark.parametrize(
    ("shape", "refusal"),
    [("plain", 1), ("all", 1), ("linked-worktree", 1), ("one-file", 0)],
)
def test_a_hook_reads_the_callers_hidden_files_from_the_index_being_committed(
    git_sandbox: GitSandbox, shape: str, refusal: int
) -> None:
    _package(git_sandbox, CLEAN)
    base = git_sandbox.commit("base")
    done = _commit_under_hook(git_sandbox, "suppressions", base, shape, NOISY)
    refused = "increased by 2" in done.stdout + done.stderr
    assert (done.returncode, refused) == (refusal, bool(refusal)), done.stderr


FILE_COMMANDS = {
    "suppressions": ("suppressions", "check"),
    "oo": ("oo", "check"),
    "coupling": ("coupling", "check"),
    "design": ("design", "check"),
    "goal": ("goal", "show"),
}


@pytest.mark.parametrize("pattern", ["src/pkg/other/", "src/pkg/other/a.py"])
@pytest.mark.parametrize("gate", FILE_COMMANDS)
def test_a_named_file_left_off_the_disk_answers_as_one_on_disk(
    cli: Cli, git_sandbox: GitSandbox, gate: str, pattern: str
) -> None:
    git_sandbox.write(
        "pyproject.toml", "[tool.oo-ratchet.goal.suppressions]\nallow = 0\n"
    )
    _package(git_sandbox, CLEAN)
    base = git_sandbox.commit("base")
    git_sandbox.write(HIDDEN, WORSE + "A = 1  # noqa\n")
    git_sandbox.commit("worse")
    base_option = () if gate == "goal" else ("--base-ref", base)
    args = (*FILE_COMMANDS[gate], HIDDEN, *base_option)
    full = cli(*args)
    git_sandbox.run_git("sparse-checkout", "set", "--no-cone", "/*", f"!/{pattern}")
    assert not (git_sandbox.root / HIDDEN).exists()
    assert cli(*args) == full


@pytest.mark.parametrize("gate", ["suppressions", "oo", "coupling"])
def test_a_named_file_that_is_not_tracked_is_not_found(
    cli: Cli, git_sandbox: GitSandbox, gate: str
) -> None:
    _package(git_sandbox, CLEAN)
    base = git_sandbox.commit("base")
    _hide(git_sandbox)
    code, out = cli(gate, "check", "src/pkg/other/no.py", "--base-ref", base)
    assert code == 2, out
    assert "Not found" in out


@pytest.mark.parametrize(
    "header",
    [b"", b"DI", b"JUNK" * 8, b"DIRC" + (9).to_bytes(4) + bytes(8)],
    ids=["empty", "truncated", "signature", "version"],
)
def test_a_damaged_index_header_stops_the_scan(
    cli: Cli, git_sandbox: GitSandbox, header: bytes
) -> None:
    _package(git_sandbox, NOISY)
    git_sandbox.commit("base")
    _hide(git_sandbox)
    (git_sandbox.root / ".git/index").write_bytes(header)
    code, out = cli("design", "list", "src/pkg")
    assert code == 2, out
    assert "index" in out


@pytest.mark.parametrize(
    "roots",
    [("../parts/one/ns", "../parts/two/ns"), ("../parts/*/ns",)],
    ids=["literal", "glob"],
)
def test_a_hidden_root_outside_the_current_folder_is_measured(
    cli: Cli,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    roots: tuple[str, ...],
) -> None:
    git_sandbox.write("parts/one/ns/a.py", CLEAN)
    git_sandbox.write("parts/two/ns/b.py", NOISY)
    git_sandbox.write("tools/readme", "x\n")
    git_sandbox.commit("base")
    _hide(git_sandbox, "parts/two")
    monkeypatch.chdir(git_sandbox.root / "tools")
    args = ("suppressions", "rebaseline", "--namespace", "ns", "--reason", "adopt")
    code, out = cli(*args, *roots)
    assert code == 0, out
    assert "-> 2" in out


def test_goal_propose_reads_a_package_left_off_the_disk(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    git_sandbox.write(
        "pyproject.toml",
        '[tool.oo-ratchet.goal.design]\nmode = "advise"\nallow = 0\n',
    )
    _package(git_sandbox, CLEAN)
    git_sandbox.commit("base")
    _hide(git_sandbox, "src")
    code, out = cli("goal", "propose", "--shortlist", "src/pkg")
    assert code == 0, out


def test_a_hidden_namespace_part_without_python_is_accepted(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    git_sandbox.write("parts/one/ns/a.py", CLEAN)
    git_sandbox.write("parts/two/ns/data.txt", "x\n")
    git_sandbox.commit("base")
    _hide(git_sandbox, "parts/two")
    args = ("design", "list", "--namespace", "ns")
    code, out = cli(*args, "parts/one/ns", "parts/two/ns")
    assert code == 0, out


@pytest.mark.parametrize("verb", ["list", "diff", "check"])
@pytest.mark.parametrize(
    "source",
    [("src/pkg/other",), ("src/pkg", "--namespace", "pkg")],
    ids=["package", "namespace"],
)
def test_design_reads_a_source_that_is_wholly_left_off_the_disk(
    cli: Cli, git_sandbox: GitSandbox, verb: str, source: tuple[str, ...]
) -> None:
    git_sandbox.write("src/pkg/other/__init__.py", FUTURE)
    git_sandbox.write(HIDDEN, WORSE)
    git_sandbox.write("readme", "x\n")
    base = git_sandbox.commit("base")
    args = ("design", verb, *source, *(() if verb == "list" else ("--base-ref", base)))
    full = cli(*args)
    assert full[0] == 0, full[1]
    _hide(git_sandbox, "src")
    assert cli(*args) == full


def test_design_check_finds_the_repository_of_a_hidden_source_from_outside_it(
    cli: Cli,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    _package(git_sandbox, CLEAN)
    base = git_sandbox.commit("base")
    _hide(git_sandbox)
    monkeypatch.chdir(tmp_path_factory.mktemp("elsewhere"))
    source = str(git_sandbox.root / "src/pkg/other")
    code, out = cli("design", "check", source, "--base-ref", base)
    assert code == 0, out


def test_design_refuses_a_directory_that_is_not_there(
    cli: Cli, git_sandbox: GitSandbox
) -> None:
    _package(git_sandbox, CLEAN)
    git_sandbox.commit("base")
    _hide(git_sandbox)
    code, out = cli("design", "list", "src/pkg/nowhere")
    assert code == 2, out
    assert "is not a directory" in out
