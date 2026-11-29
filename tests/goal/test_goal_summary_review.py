"""``goal summary`` agrees with ``goal show`` however a package is spelled."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
from typing import TYPE_CHECKING, Any

import pytest

from oo_ratchet.__main__ import main as dispatch
from tests.conftest import GitSandbox
from tests.layers_repo import PYPROJECT

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.slow

ENFORCED = PYPROJECT + '\n[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 0\n'
VIOLATION = "import {pkg}.service\n"
SEPARATOR = "fix" + chr(0x2028) + "kernel"


def run_json(
    capsys: pytest.CaptureFixture[str], *argv: str
) -> tuple[int, dict[str, Any]]:
    """Run the dispatcher and return its exit code and JSON document."""
    capsys.readouterr()
    code = dispatch(list(argv))
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip().startswith("{") else {}


def layers_count(show: dict[str, Any]) -> int:
    """Return the layers gap count of a ``goal show --json`` document."""
    count: int = next(t["count"] for t in show["targets"] if t["check"] == "layers")
    return count


def sandbox_in(tmp_path: Path, name: str) -> GitSandbox:
    """Return a git sandbox in ``tmp_path/name``."""
    root = tmp_path / name
    root.mkdir()
    return GitSandbox(root)


def test_a_package_at_the_repository_root_keeps_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "shop")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    box.write("pyproject.toml", ENFORCED)
    box.write("__init__.py", "")
    box.write("kernel.py", VIOLATION.format(pkg="shop"))
    box.write("service.py", "")
    box.write("cli.py", "")
    start = box.commit("start")
    box.write("README.md", "x\n")
    box.commit("docs")
    _, show = run_json(capsys, "goal", "show", str(box.root), "--json")
    _, summ = run_json(
        capsys, "goal", "summary", str(box.root), "--since", start, "--json"
    )
    assert layers_count(show) == 1
    assert summ["start"]["counts"]["layers"]["0"] == 1
    assert summ["commits"][-1]["counts"]["layers"]["0"] == 1


def test_a_committed_symlink_alias_of_a_package_keeps_the_alias_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    box.write("pyproject.toml", ENFORCED)
    box.write("lib/realpkg/__init__.py", "")
    box.write("lib/realpkg/kernel.py", VIOLATION.format(pkg="app"))
    box.write("lib/realpkg/service.py", "")
    box.write("lib/realpkg/cli.py", "")
    (box.root / "app").symlink_to("lib/realpkg")
    start = box.commit("start")
    box.write("README.md", "x\n")
    box.commit("docs")
    alias = box.root / "app"
    _, show = run_json(capsys, "goal", "show", str(alias), "--json")
    _, summ = run_json(
        capsys, "goal", "summary", str(alias), "--since", start, "--json"
    )
    assert layers_count(show) == 1
    assert summ["start"]["counts"]["layers"]["0"] == 1


def test_an_unchanged_suppression_is_not_cleared_and_added(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    box.write(
        "pyproject.toml",
        '[tool.oo-ratchet.goal.suppressions]\nmode = "enforce"\nallow = 0\n',
    )
    box.write("src/app/__init__.py", "")
    box.write("src/app/mod.py", "VALUE = 1  # noqa: E501\n")
    start = box.commit("start")
    box.write("README.md", "unrelated\n")
    box.commit("docs")
    code, summ = run_json(
        capsys, "goal", "summary", str(box.root / "src" / "app"),
        "--since", start, "--json",
    )  # fmt: skip
    last = summ["commits"][-1]
    assert code == 1
    assert last["causes_cleared"] == []
    assert last["added"] == {}
    assert last["traded"] is False


def committed_two_level(box: GitSandbox) -> str:
    """Commit a root pyproject (allow 9) and a nested one (allow 0); return start."""
    box.write("pyproject.toml", ENFORCED.replace("allow = 0", "allow = 9"))
    box.write("src/pyproject.toml", ENFORCED)
    box.write("src/app/__init__.py", "")
    box.write("src/app/kernel.py", VIOLATION.format(pkg="app"))
    box.write("src/app/service.py", "")
    box.write("src/app/cli.py", "")
    start = box.commit("start")
    box.write("README.md", "x\n")
    box.commit("docs")
    return start


def test_an_untracked_nearer_pyproject_does_not_change_the_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    box.write("pyproject.toml", ENFORCED)
    box.write("src/app/__init__.py", "")
    box.write("src/app/kernel.py", VIOLATION.format(pkg="app"))
    box.write("src/app/service.py", "")
    box.write("src/app/cli.py", "")
    start = box.commit("start")
    box.write("README.md", "x\n")
    box.commit("docs")
    src = str(box.root / "src" / "app")
    clean = run_json(capsys, "goal", "summary", src, "--since", start, "--json")
    box.write("src/pyproject.toml", "[project]\nname = 'stray'\n")
    dirty = run_json(capsys, "goal", "summary", src, "--since", start, "--json")
    assert clean[0] == 1
    assert dirty == clean


def test_deleting_the_live_copy_of_the_committed_nearest_pyproject_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    start = committed_two_level(box)
    src = str(box.root / "src" / "app")
    clean = run_json(capsys, "goal", "summary", src, "--since", start, "--json")
    (box.root / "src" / "pyproject.toml").unlink()
    after = run_json(capsys, "goal", "summary", src, "--since", start, "--json")
    assert clean[0] == 1
    assert after == clean


def history_repo(box: GitSandbox) -> str:
    """Commit a package with a violation, then a fix; return the start commit."""
    box.write("pyproject.toml", ENFORCED)
    box.write("src/app/__init__.py", "")
    box.write("src/app/kernel.py", VIOLATION.format(pkg="app"))
    box.write("src/app/service.py", "")
    box.write("src/app/cli.py", "")
    start = box.commit("start")
    box.write("src/app/kernel.py", "VALUE = 1\n")
    box.commit("fix")
    return start


def test_a_unicode_line_separator_in_a_subject_is_kept_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    start = history_repo(box)
    box.write("README.md", "x\n")
    box.commit(SEPARATOR)
    code, summ = run_json(
        capsys, "goal", "summary", str(box.root / "src" / "app"),
        "--since", start, "--json",
    )  # fmt: skip
    assert code == 0
    assert summ["commits"][-1]["subject"] == SEPARATOR


def test_log_show_signature_does_not_leak_into_the_commit_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    start = history_repo(box)
    fake = tmp_path / "fakegpg"
    fake.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stderr.write('gpg: Good signature\\n')\n"
        "sys.exit(0)\n"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    head = box.run_git("rev-parse", "HEAD").strip()
    body = box.run_git("cat-file", "commit", head)
    header, _, message = body.partition("\n\n")
    armor = "gpgsig -----BEGIN PGP SIGNATURE-----\n \n x\n -----END PGP SIGNATURE-----"
    signed = f"{header}\n{armor}\n\n{message}"
    new = subprocess.run(
        ["git", "hash-object", "-w", "-t", "commit", "--stdin"],
        cwd=box.root,
        input=signed,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    box.run_git("update-ref", "HEAD", new.strip())
    box.run_git("config", "log.showSignature", "true")
    box.run_git("config", "gpg.program", str(fake))
    code, summ = run_json(
        capsys, "goal", "summary", str(box.root / "src" / "app"),
        "--since", start, "--json",
    )  # fmt: skip
    assert code == 0, summ
    assert len(summ["commits"]) == 1, summ


def test_the_guide_tells_the_agent_to_record_start_before_round_one() -> None:
    from importlib import resources

    text = resources.files("oo_ratchet.goal").joinpath("improve.md").read_text()
    before_rounds = text.split("EACH ROUND")[0]
    assert "git rev-parse HEAD" in before_rounds
    assert "START" in before_rounds


def test_a_historical_symlink_leaving_the_checkout_is_refused_unread(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    outside = tmp_path / "outside.py"
    outside.write_text("SECRET = 1  # noqa: E501\n")
    box.write(
        "pyproject.toml",
        '[tool.oo-ratchet.goal.suppressions]\nmode = "enforce"\nallow = 0\n',
    )
    box.write("src/app/__init__.py", "")
    (box.root / "src" / "app" / "leak.py").symlink_to(outside)
    start = box.commit("start")
    (box.root / "src" / "app" / "leak.py").unlink()
    box.commit("remove the link")
    capsys.readouterr()
    code = dispatch(
        ["goal", "summary", str(box.root / "src" / "app"), "--since", start, "--json"]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert f"at {start}" in captured.err
    assert "leak.py" in captured.err
    assert "outside.py" not in captured.out
    assert "noqa" not in captured.out
    assert list(scratch.iterdir()) == []


def agree(capsys: pytest.CaptureFixture[str], target: Path, start: str) -> None:
    """Require ``goal show`` and a summary of HEAD to give the same answer."""
    code_show, show = run_json(capsys, "goal", "show", str(target), "--json")
    code_sum, summ = run_json(
        capsys, "goal", "summary", str(target), "--since", start, "--json"
    )
    assert code_sum == code_show
    assert summ["met"] == show["met"]
    want = [(t["check"], t["count"], t["allow"]) for t in show["targets"]]
    got = [(t["check"], t["count"], t["allow"]) for t in summ["targets"]]
    assert got == want


def test_a_symlink_alias_takes_its_goal_from_the_project_goal_show_uses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    box.write("pyproject.toml", ENFORCED.replace("allow = 0", "allow = 5"))
    box.write("lib/pyproject.toml", ENFORCED)
    box.write("lib/realpkg/__init__.py", "")
    box.write("lib/realpkg/kernel.py", VIOLATION.format(pkg="app"))
    box.write("lib/realpkg/service.py", "")
    box.write("lib/realpkg/cli.py", "")
    (box.root / "app").symlink_to("lib/realpkg")
    start = box.commit("start")
    _, show = run_json(capsys, "goal", "show", str(box.root / "app"), "--json")
    assert show["met"] is False
    agree(capsys, box.root / "app", start)


def test_a_committed_symlinked_pyproject_is_read_through_the_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    box.write("config/real.toml", ENFORCED)
    (box.root / "pyproject.toml").symlink_to("config/real.toml")
    box.write("src/app/__init__.py", "")
    box.write("src/app/kernel.py", VIOLATION.format(pkg="app"))
    box.write("src/app/service.py", "")
    box.write("src/app/cli.py", "")
    start = box.commit("start")
    agree(capsys, box.root / "src" / "app", start)


def test_show_and_summary_agree_for_a_plain_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    start = history_repo(box)
    agree(capsys, box.root / "src" / "app", start)


def test_a_symlink_to_the_repository_root_exits_2_naming_the_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = sandbox_in(tmp_path, "shop")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    box.write("pyproject.toml", ENFORCED)
    box.write("__init__.py", "")
    box.write("kernel.py", "")
    start = box.commit("start")
    link = tmp_path / "link"
    link.symlink_to(box.root)
    capsys.readouterr()
    code = dispatch(["goal", "summary", str(link), "--since", start, "--json"])
    err = capsys.readouterr().err
    assert code == 2
    assert str(link) in err
    assert "subpath" not in err
    assert "failed unexpectedly" not in err


def test_a_localized_git_does_not_hide_the_root_pyproject(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    wrapper_dir = tmp_path / "bin"
    wrapper_dir.mkdir()
    real = subprocess.run(
        ["which", "git"], capture_output=True, text=True, check=True
    ).stdout.strip()
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        f"#!{sys.executable}\nimport subprocess, sys\n"
        f"r = subprocess.run([{real!r}, *sys.argv[1:]],\n"
        "    capture_output=True, text=True)\n"
        "sys.stdout.write(r.stdout)\n"
        "sys.stderr.write(r.stderr.replace('does not exist in', 'nexiste pas dans')"
        ".replace('exists on disk, but not in', 'existe sur le disque'))\n"
        "sys.exit(r.returncode)\n"
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{wrapper_dir}{os.pathsep}{os.environ['PATH']}")
    box = sandbox_in(tmp_path, "repo")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    start = history_repo(box)
    code, summ = run_json(
        capsys, "goal", "summary", str(box.root / "src" / "app"),
        "--since", start, "--json",
    )  # fmt: skip
    assert code == 0, summ
