"""``enable`` and ``disable`` at local scope (the default) and project scope."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

IGNORE = (
    ".punt-labs/local/\nCLAUDE.local.md\n.claude/settings.local.json\n"
    ".*.punt-import.lock\n"
)
LINE = "@.punt-labs/oo-ratchet/CLAUDE.md"
LOCAL_LINE = "@.punt-labs/local/oo-ratchet/CLAUDE.md"
LOCAL = ".punt-labs/local/oo-ratchet"
PROJECT = ".punt-labs/oo-ratchet"


@pytest.fixture
def box(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> GitSandbox:
    """Return a repository that ignores the personal paths, made the cwd."""
    git_sandbox.write(".gitignore", IGNORE)
    git_sandbox.write("CLAUDE.md", "# Mine\n")
    git_sandbox.commit("start")
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox


def _status(box: GitSandbox) -> str:
    return box.run_git("status", "--porcelain", "--untracked-files=all")


def _local_on(root: Path) -> bool:
    return (root / LOCAL / "enabled").is_file() and LOCAL_LINE in (
        root / "CLAUDE.local.md"
    ).read_text()


def _project_on(root: Path) -> bool:
    return (root / PROJECT / "enabled").is_file() and LINE in (
        root / "CLAUDE.md"
    ).read_text()


def test_bare_enable_writes_no_tracked_or_committable_file(box: GitSandbox) -> None:
    assert main(["enable"]) == 0
    assert _status(box) == ""
    assert _local_on(box.root)
    assert (box.root / LOCAL / "CLAUDE.md").is_file()
    assert not (box.root / PROJECT).exists()


def test_project_scope_writes_the_committed_marker_and_import(box: GitSandbox) -> None:
    assert main(["enable", "--scope", "project"]) == 0
    assert _project_on(box.root)
    assert _status(box).splitlines() == [
        " M CLAUDE.md",
        "?? .claude/settings.json",
        f"?? {PROJECT}/CLAUDE.md",
        f"?? {PROJECT}/enabled",
        f"?? {PROJECT}/granted.json",
    ]
    assert not (box.root / "CLAUDE.local.md").exists()


def test_disable_of_one_scope_leaves_the_other_alone(box: GitSandbox) -> None:
    assert main(["enable"]) == 0
    assert main(["enable", "--scope", "project"]) == 0
    assert main(["disable", "--scope", "project"]) == 0
    assert _local_on(box.root)
    assert not _project_on(box.root)
    assert main(["enable", "--scope", "project"]) == 0
    assert main(["disable"]) == 0
    assert _project_on(box.root)
    assert not _local_on(box.root)


def test_bare_disable_in_a_project_enabled_repository_marks_this_checkout_off(
    box: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["enable", "--scope", "project"]) == 0
    box.commit("enabled")
    capsys.readouterr()
    assert main(["disable"]) == 0
    assert "still loads" in capsys.readouterr().out
    assert (box.root / LOCAL / "disabled").is_file()
    assert _status(box) == ""
    assert main(["enable"]) == 0
    assert not (box.root / LOCAL / "disabled").exists()
    assert not (box.root / LOCAL / "enabled").exists()
    assert not (box.root / "CLAUDE.local.md").exists()
    assert _status(box) == ""


@pytest.mark.parametrize("scope", ["local", "project"])
@pytest.mark.parametrize("verb", ["enable", "disable"])
def test_a_second_run_of_either_scope_changes_nothing(
    box: GitSandbox, scope: str, verb: str, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--scope", scope]
    assert main(["enable", *args]) == 0
    assert main([verb, *args]) == 0
    files = [p for p in box.root.rglob("*") if p.is_file() and ".git" not in p.parts]
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in files}
    capsys.readouterr()
    assert main([verb, *args]) == 0
    assert "nothing changed" in capsys.readouterr().out
    files = [p for p in box.root.rglob("*") if p.is_file() and ".git" not in p.parts]
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in files} == before


@pytest.mark.parametrize(("args", "scope"), [([], "local"), (["project"], "project")])
@pytest.mark.usefixtures("box")
def test_json_names_the_scope(
    args: list[str],
    scope: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    flags = ["--scope", *args] if args else []
    for verb in ("enable", "disable"):
        capsys.readouterr()
        assert main([verb, *flags, "--json"]) == 0
        report = json.loads(capsys.readouterr().out)
        assert report["scope"] == scope
        assert report["changed"]
        committed = [change["path"] for change in report["changed"]]
        assert report["commit"] == (committed if scope == "project" else [])


@pytest.mark.parametrize("fault", ["not ignored", "tracked", "linked"])
def test_bare_enable_writes_and_warns_about_a_path_git_would_commit(
    box: GitSandbox, fault: str, capsys: pytest.CaptureFixture[str]
) -> None:
    if fault == "not ignored":
        box.write(".gitignore", ".punt-labs/local/\n.claude/settings.local.json\n")
    elif fault == "tracked":
        box.write("CLAUDE.local.md", "mine\n")
        box.run_git("add", "-f", "CLAUDE.local.md")
    else:
        (box.root / "CLAUDE.local.md").symlink_to("CLAUDE.md")
    named = "CLAUDE.md" if fault == "linked" else "CLAUDE.local.md"
    for _ in range(2):  # a run that changes nothing warns again
        capsys.readouterr()
        assert main(["enable", "--json"]) == 0
        captured = capsys.readouterr()
        assert json.loads(captured.out)["not_ignored"] == [named]
        warnings = captured.err.splitlines()
        assert len(warnings) == 1
        assert warnings[0].startswith("oo-ratchet: warning: ")
        for needle in (named, ".punt-labs/local/", "CLAUDE.local.md"):
            assert needle in warnings[0]
    assert _local_on(box.root)


@pytest.mark.usefixtures("box")
def test_ignored_local_files_draw_no_warning(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["enable", "--json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["not_ignored"] == []
    assert captured.err == ""


def test_an_unknown_scope_is_a_usage_error(
    box: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["enable", "--scope", "user"]) == 2
    assert "oo-ratchet: error: " in capsys.readouterr().err
    assert _status(box) == ""
