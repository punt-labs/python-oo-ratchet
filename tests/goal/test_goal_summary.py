"""``goal summary SRC --since SHA``: how the code moved, measured from git history."""

from __future__ import annotations

import json
import subprocess
import tarfile
import tempfile
import zipfile
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.adapters.gitrepo import GitRepo
from tests.layers_repo import PYPROJECT
from tests.programs import program

if TYPE_CHECKING:
    from tests.conftest import GitSandbox
    from tests.layers_repo import LayersRepo

pytestmark = pytest.mark.slow

ENFORCED = PYPROJECT + '\n[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 0\n'
CLEAN_KERNEL = "VALUE = 1\n"


def summary(src: Path, since: str, *flags: str) -> int:
    """Run ``goal summary`` through the real dispatcher."""
    return dispatch(["goal", "summary", str(src), "--since", since, *flags])


def test_goal_summary_since_sha_counts_gaps_closed(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start, "--json")
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert document["start"]["counts"]["layers"] == {"0": 1, "1": 0, "2": 0}
    last = document["commits"][-1]
    assert last["counts"]["layers"] == {"0": 0, "1": 0, "2": 0}
    assert last["causes_cleared"] == ["layers:edge:kernel:app.service"]
    assert document["met"] is True


def tree_state(root: Path) -> dict[str, bytes]:
    """Return every file under ``root`` outside ``.git`` with its bytes."""
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


def test_text_report_names_the_cause_and_the_net_change(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start)
    out = capsys.readouterr().out
    assert code == 0
    assert "Session summary: 1 commit since" in out
    assert "cause worked: layers:edge:kernel:app.service" in out
    assert "layers: tier 0: -1, tier 1: +0, tier 2: +0" in out
    assert "At the last commit the goal is met." in out


def test_unmet_enforced_target_at_the_last_commit_exits_1(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.edit("service", "import app.kernel\nimport app.cli\n")
    repo.commit()
    capsys.readouterr()
    assert summary(repo.root / "src" / "app", start) == 1
    assert "NOT MET" in capsys.readouterr().out


def test_clearing_one_cause_while_adding_another_is_a_trade(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.edit("kernel", CLEAN_KERNEL)
    repo.edit("service", "import app.kernel\nimport app.cli\n")
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start, "--json")
    last = json.loads(capsys.readouterr().out)["commits"][-1]
    assert code == 1
    assert last["traded"] is True
    assert last["added"] == {"0": 1}


def test_an_unknown_sha_exits_2_and_names_it(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", "deadbeef00")
    captured = capsys.readouterr()
    assert code == 2
    assert "deadbeef00 does not name a commit" in captured.err
    assert captured.out == ""


def test_a_sha_that_is_not_an_ancestor_of_head_exits_2(
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    base = repo.commit()
    git_sandbox.run_git("checkout", "-q", "-b", "side")
    repo.edit("kernel", CLEAN_KERNEL)
    side = repo.commit()
    git_sandbox.run_git("checkout", "-q", base)
    repo.edit("service", "import app.kernel\n# main\n")
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", side)
    assert code == 2
    assert f"{side} is not an ancestor of HEAD" in capsys.readouterr().err


def test_a_source_missing_at_the_start_commit_exits_2_naming_the_sha(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.write("src/other/__init__.py", "")
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "other", start)
    assert code == 2
    assert f"is not a directory at {start}" in capsys.readouterr().err


def test_since_defaults_to_where_the_branch_left_main(
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", start)
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    capsys.readouterr()
    code = dispatch(["goal", "summary", str(repo.root / "src" / "app"), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert document["start"]["counts"]["layers"] == {"0": 1, "1": 0, "2": 0}
    assert document["commits"][-1]["counts"]["layers"] == {"0": 0, "1": 0, "2": 0}


def test_without_origin_main_since_must_be_named(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    repo.commit()
    capsys.readouterr()
    assert dispatch(["goal", "summary", str(repo.root / "src" / "app")]) == 2
    err = capsys.readouterr().err
    assert "--since SHA" in err
    assert "origin/main" in err
    assert "+refs/heads/main:refs/remotes/origin/main" in err


def test_no_scratch_directory_and_no_worktree_is_left_behind(
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scratch = tmp_path_factory.mktemp("scratch")
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    assert summary(repo.root / "src" / "app", start) == 0
    assert list(scratch.iterdir()) == []
    listing = git_sandbox.run_git("worktree", "list", "--porcelain")
    assert listing.count("worktree ") == 1


def test_the_work_tree_is_byte_identical_after_every_outcome(
    repo: LayersRepo, git_sandbox: GitSandbox
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    repo.edit("service", "import app.kernel\n# uncommitted\n")
    repo.write("src/app/untracked.py", "X = 1\n")
    src = repo.root / "src" / "app"
    before = tree_state(repo.root)
    status = git_sandbox.run_git("status", "--porcelain")
    codes = [
        summary(src, start),
        summary(src, "nonsense"),
        summary(src, start, "--json"),
    ]
    assert codes == [0, 2, 0]
    assert tree_state(repo.root) == before
    assert git_sandbox.run_git("status", "--porcelain") == status


def test_guide_prints_improve_md_and_exits_0(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert dispatch(["goal", "guide"]) == 0
    printed = capsys.readouterr().out
    shipped = resources.files("oo_ratchet.goal").joinpath("improve.md")
    assert printed == shipped.read_text(encoding="utf-8")
    assert printed.startswith("You are a coding agent improving the architecture")
    assert "oo-ratchet goal summary SOURCE_DIR --since START" in printed


def test_guide_takes_no_arguments(capsys: pytest.CaptureFixture[str]) -> None:
    assert dispatch(["goal", "guide", "extra"]) == 2
    assert "unexpected extra argument" in capsys.readouterr().err


def test_improve_md_ships_in_the_wheel_and_the_sdist(tmp_path: Path) -> None:
    subprocess.run(
        [program("uv"), "build", "--out-dir", str(tmp_path)],
        cwd=Path(__file__).parents[2],
        check=True,
        capture_output=True,
    )
    wheel = next(tmp_path.glob("*.whl"))
    sdist = next(tmp_path.glob("*.tar.gz"))
    with zipfile.ZipFile(wheel) as z:
        assert "oo_ratchet/goal/improve.md" in z.namelist()
    with tarfile.open(sdist) as t:
        assert any(n.endswith("src/oo_ratchet/goal/improve.md") for n in t.getnames())


def test_a_start_reachable_only_through_a_merge_second_parent_exits_2(
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    base = repo.commit()
    git_sandbox.run_git("checkout", "-q", "-b", "side")
    repo.edit("kernel", CLEAN_KERNEL)
    side = repo.commit()
    git_sandbox.run_git("checkout", "-q", base)
    repo.edit("service", "import app.kernel\nimport app.cli\n")
    repo.commit()
    git_sandbox.run_git("merge", "--no-ff", "-q", "side", "-m", "merge side")
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", side)
    captured = capsys.readouterr()
    assert code == 2
    assert f"{side} is not on the first-parent path to HEAD" in captured.err
    assert captured.out == ""


def test_an_uncommitted_edit_of_the_goal_table_changes_nothing(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.edit("service", "import app.kernel\n# next\n")
    repo.commit()
    repo.write("pyproject.toml", ENFORCED.replace("allow = 0", "allow = 9"))
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start)
    out = capsys.readouterr().out
    assert code == 1
    assert "0 allowed" in out
    assert "9 allowed" not in out


def test_a_head_without_a_goal_table_exits_2_even_if_the_work_tree_has_one(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", PYPROJECT)
    start = repo.commit()
    repo.write("pyproject.toml", ENFORCED)
    capsys.readouterr()
    assert summary(repo.root / "src" / "app", start) == 2
    assert "no [tool.oo-ratchet.goal] table" in capsys.readouterr().err


def test_another_worktree_whose_folder_is_away_stays_registered(
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    other = elsewhere / "other"
    git_sandbox.run_git("worktree", "add", "-q", "--detach", str(other), start)
    other.rename(elsewhere / "moved")
    assert summary(repo.root / "src" / "app", start) == 0
    listing = git_sandbox.run_git("worktree", "list", "--porcelain")
    assert f"worktree {other}" in listing
    assert listing.count("worktree ") == 2


def test_a_commit_without_pyproject_never_reads_one_above_the_scratch_dir(
    repo: LayersRepo,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    planted = tmp_path_factory.mktemp("planted")
    (planted / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    scratch = planted / "tmp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    (repo.root / "pyproject.toml").unlink()
    start = repo.commit()
    repo.write("pyproject.toml", ENFORCED)
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start)
    captured = capsys.readouterr()
    assert code == 2
    assert f"no pyproject.toml at {start}" in captured.err
    assert "[tool.oo-ratchet.layers]" in captured.err


def test_the_guide_says_exit_1_is_an_answer_and_matches_the_design_text() -> None:
    guide = resources.files("oo_ratchet.goal").joinpath("improve.md")
    text = guide.read_text(encoding="utf-8")
    design = (
        Path(__file__).parents[2] / "docs/architecture/goal-mode-design.md"
    ).read_text(encoding="utf-8")
    sentence = "Exit 1 from oo-ratchet goal show means"
    assert " ".join(sentence.split()) in " ".join(text.split())
    assert text in design


def test_a_failed_worktree_removal_warns_with_the_path_and_the_prune_command(
    repo: LayersRepo,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    scratch = tmp_path_factory.mktemp("scratch")
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    real = GitRepo.worktree

    def refuse_remove(
        self: GitRepo, args: list[str], timeout: float = 10
    ) -> subprocess.CompletedProcess[str]:
        if args[0] == "remove":
            return subprocess.CompletedProcess(args, 1, "", "no")
        return real(self, args, timeout)

    monkeypatch.setattr(GitRepo, "worktree", refuse_remove)
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start)
    assert code == 0
    # Only the lock file stays, by which the next run finds the registration.
    left = [p.name for p in scratch.rglob("*") if not p.is_dir()]
    assert set(left) == {".oo-ratchet-run.lock"}
    text = capsys.readouterr().err
    assert "git worktree prune" in text
    assert scratch.name in text
    assert "oo-scratch-" in text


def test_the_default_since_survives_merging_main_into_the_branch(
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    fork = repo.commit()
    git_sandbox.run_git("checkout", "-q", "-b", "side")
    repo.edit("service", "import app.kernel\n# main moved\n")
    moved = repo.commit()
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", moved)
    git_sandbox.run_git("checkout", "-q", "-b", "feature", fork)
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    git_sandbox.run_git("merge", "-q", "--no-edit", moved)
    capsys.readouterr()
    code = dispatch(["goal", "summary", str(repo.root / "src" / "app"), "--json"])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert len(json.loads(captured.out)["commits"]) == 2


def test_an_empty_since_is_refused_not_defaulted(
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", start)
    capsys.readouterr()
    assert summary(repo.root / "src" / "app", "") == 2
    assert capsys.readouterr().out == ""


def test_a_failed_fork_point_lookup_is_reported_not_replaced(
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    start = repo.commit()
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", start)
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    real = GitRepo.run

    def fail_rev_list(
        self: GitRepo, args: list[str], timeout: float = 30.0
    ) -> str | None:
        return None if args[0] == "rev-list" else real(self, args, timeout)

    monkeypatch.setattr(GitRepo, "run", fail_rev_list)
    capsys.readouterr()
    assert dispatch(["goal", "summary", str(repo.root / "src" / "app")]) == 2
    assert "git could not list the commits" in capsys.readouterr().err


def test_an_unrelated_origin_main_is_not_called_missing(
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo.write("pyproject.toml", ENFORCED)
    repo.commit()
    git_sandbox.run_git("checkout", "-q", "--orphan", "other")
    other = repo.commit()
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", other)
    git_sandbox.run_git("checkout", "-q", "--orphan", "unrelated")
    repo.edit("kernel", CLEAN_KERNEL)
    repo.commit()
    capsys.readouterr()
    assert dispatch(["goal", "summary", str(repo.root / "src" / "app")]) == 2
    assert "shares history with HEAD" in capsys.readouterr().err
