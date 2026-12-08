"""A git command that fails is an incomplete scan; only a missing ref is absence.

``resolve`` used to read every nonzero git exit as "unresolved", and without
``--require-base`` and a baseline that passed as a first adoption.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from oo_ratchet.core.adapters.gitrepo import GitRepo
from tests.incomplete_scan.scan_cli import CLEAN, commit, run

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow


def _corrupt_origin_main(git_sandbox: GitSandbox) -> str:
    """Point origin/main at the first commit, then delete that commit's object."""
    root = commit(git_sandbox, {"pkg/__init__.py": CLEAN})
    first = git_sandbox.run_git("rev-parse", "HEAD").strip()
    commit(git_sandbox, {"pkg/a.py": CLEAN})
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", first)
    loose = root / ".git" / "objects" / first[:2] / first[2:]
    loose.chmod(0o644)
    loose.unlink()
    return first


@pytest.mark.parametrize("gate", ["oo", "coupling"])
def test_a_merge_base_git_cannot_compute_exits_2(
    gate: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # No --require-base and no baseline: read as "unresolved", this passed as
    # a first adoption.
    _corrupt_origin_main(git_sandbox)
    monkeypatch.chdir(git_sandbox.root)
    code, out = run(capsys, gate, "check", "pkg")
    assert code == 2, out
    assert "incomplete scan: git cannot compute the merge base of origin/main" in out


def test_a_base_ref_naming_a_missing_commit_exits_2(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _corrupt_origin_main(git_sandbox)
    monkeypatch.chdir(git_sandbox.root)
    code, out = run(capsys, "oo", "check", "pkg", "--base-ref", "origin/main")
    assert code == 2, out
    assert "incomplete scan: git cannot read the commit origin/main" in out


def test_a_ref_that_does_not_exist_is_still_unresolved(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(commit(git_sandbox, {"pkg/__init__.py": CLEAN}))
    code, out = run(
        capsys, "oo", "check", "pkg", "--base-ref", "nosuch", "--require-base"
    )
    assert code == 1, out
    assert "unresolvable" in out


def test_a_missing_git_binary_exits_2(
    git_sandbox: GitSandbox,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(commit(git_sandbox, {"pkg/__init__.py": CLEAN}))
    monkeypatch.setenv("PATH", str(tmp_path_factory.mktemp("no-git")))
    code, out = run(capsys, "oo", "check", "pkg")
    assert code == 2, out
    assert "incomplete scan: git did not run" in out


def test_a_single_file_source_finds_its_repository(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = commit(
        git_sandbox,
        {
            "pyproject.toml": '[project]\nname = "pkg"\n\n'
            '[tool.oo-ratchet.goal.oo]\nmode = "advise"\nallow = 0\n',
            "pkg/__init__.py": CLEAN,
            "pkg/a.py": CLEAN,
        },
    )
    monkeypatch.chdir(root)
    head = git_sandbox.run_git("rev-parse", "HEAD").strip()
    code, out = run(capsys, "goal", "summary", "pkg/a.py", "--since", head)
    # git now runs in pkg/, so the summary's own check answers, not an OSError.
    assert "Errno 20" not in out
    assert code == 2, out
    assert "oo-ratchet goal summary: error: pkg/a.py is not a directory at HEAD" in out


def test_git_is_read_in_the_c_locale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A translated "not a git repository" must still read as outside a repo.

    This host's git may carry no translations, so the test also asserts that
    every git call from ``gitrepo`` overrides the locale.
    """
    seen: list[dict[str, str]] = []
    real = subprocess.run

    def spy(*args: Any, **kwargs: Any) -> Any:
        env = kwargs.get("env")
        seen.append(dict(env) if isinstance(env, dict) else {})
        return real(*args, **kwargs)

    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text(CLEAN)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.setenv(name, "de_DE.UTF-8")
    monkeypatch.setenv("LANGUAGE", "de")
    monkeypatch.setattr(subprocess, "run", spy)
    code, out = run(capsys, "coupling", "show", "pkg", "--per-file")
    assert code == 0, out
    assert seen, "git was never run"
    assert all(e.get("LC_ALL") == "C" and e.get("LANGUAGE") == "C" for e in seen)


def test_a_translated_git_still_reads_a_missing_path_as_absent(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``show`` and ``exists_at`` read git's "does not exist" in any locale.

    git here translates its messages under ``LANGUAGE=de``; a ``show`` or
    ``exists_at`` that ran git in the user's locale would read the German
    answer as a failure instead of as an absent path.
    """
    root = commit(git_sandbox, {"pkg/__init__.py": CLEAN})
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.setenv(name, "de_DE.UTF-8")
    monkeypatch.setenv("LANGUAGE", "de")
    repo = GitRepo.stateless(root)
    assert repo.show("HEAD", "missing.json") is None
    assert repo.exists_at("HEAD", "missing.json") is False
    assert repo.exists_at("HEAD", "pkg/__init__.py") is True


def _german(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.setenv(name, "de_DE.UTF-8")
    monkeypatch.setenv("LANGUAGE", "de")


def _is_git(argv: list[str]) -> bool:
    """Return whether ``argv`` starts git, however its path was resolved."""
    return Path(argv[0]).name == "git"


def _spy(monkeypatch: pytest.MonkeyPatch) -> list[tuple[list[str], dict[str, str]]]:
    """Record the argv and env of every ``subprocess.run`` call."""
    seen: list[tuple[list[str], dict[str, str]]] = []
    real = subprocess.run

    def spy(*args: Any, **kwargs: Any) -> Any:
        env = kwargs.get("env")
        seen.append(([str(a) for a in args[0]], dict(env) if env else {}))
        return real(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    return seen


def _c_locale(env: dict[str, str]) -> bool:
    return env.get("LC_ALL") == "C" and env.get("LANGUAGE") == "C"


def test_a_first_adoption_check_passes_under_a_translated_git(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No committed baseline is a first adoption in every language."""
    monkeypatch.chdir(commit(git_sandbox, {"pkg/__init__.py": CLEAN}))
    _german(monkeypatch)
    code, out = run(capsys, "oo", "check", "pkg", "--base-ref", "HEAD")
    assert code == 0, out
    assert "existiert nicht" not in out


def test_a_check_reads_every_git_answer_in_the_c_locale(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A ``--check`` reaches ``git show``; it too runs in the C locale."""
    monkeypatch.chdir(commit(git_sandbox, {"pkg/__init__.py": CLEAN}))
    _german(monkeypatch)
    seen = _spy(monkeypatch)
    code, out = run(capsys, "oo", "check", "pkg", "--base-ref", "HEAD")
    assert code == 0, out
    gits = [(argv, env) for argv, env in seen if argv and _is_git(argv)]
    assert any("show" in argv for argv, _ in gits), gits
    assert [argv for argv, env in gits if not _c_locale(env)] == []


def test_archive_paths_runs_git_in_the_c_locale(
    git_sandbox: GitSandbox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = commit(git_sandbox, {"pkg/__init__.py": CLEAN})
    _german(monkeypatch)
    repo = GitRepo.stateless(root)
    seen = _spy(monkeypatch)
    repo.archive_paths("HEAD", ["pkg/__init__.py"], tmp_path / "out")
    archives = [env for argv, env in seen if _is_git(argv) and argv[1] == "archive"]
    assert archives
    assert all(_c_locale(env) for env in archives)
    assert (tmp_path / "out" / "pkg" / "__init__.py").read_text() == CLEAN
