"""Fences the line reader must not mistake, the guide's commands, emptied hosts."""

from __future__ import annotations

import json
import re
import shlex
from importlib import resources
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from tests.programs import program

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

LINE = "@.punt-labs/oo-ratchet/CLAUDE.md"
PROJECT = ("--scope", "project")
SPAN = "```make check``` runs it\n"
BULLET = "- ```bash\n  make check\n  ```\n"
NUMBERED = "10. ```bash\n    make check\n    ```\n"


@pytest.fixture
def root(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a fresh repository, made the working directory."""
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox.root


@pytest.mark.parametrize("prose", [SPAN, BULLET, NUMBERED])
def test_code_that_opens_no_fence_blocks_neither_verb(root: Path, prose: str) -> None:
    host = root / "CLAUDE.md"
    host.write_text(prose)
    assert main(["enable", *PROJECT]) == 0
    assert host.read_text() == f"{prose}{LINE}\n"
    host.write_text(f"{prose}{LINE}\n")
    assert main(["disable", *PROJECT]) == 0
    assert host.read_text() == prose


@pytest.mark.parametrize(
    ("real", "block"),
    [
        (f"{LINE}\n", f"```text\n{LINE}\n```\n"),
        (f"{LINE}\n\n", f"~~~\n{LINE}\n"),  # a block that never closes
        ("", f"```text\n{LINE}\n```\n"),
    ],
)
def test_disable_leaves_a_copy_inside_a_code_block(
    root: Path, real: str, block: str
) -> None:
    assert main(["enable", *PROJECT]) == 0
    (root / "CLAUDE.md").write_text(f"# Mine\n{real}{block}")
    assert main(["disable", *PROJECT]) == 0
    kept = real.removeprefix(f"{LINE}\n")
    assert (root / "CLAUDE.md").read_text() == f"# Mine\n{kept}{block}"
    assert not (root / ".punt-labs/oo-ratchet/enabled").exists()


@pytest.mark.parametrize(
    ("scope", "host"), [("project", "CLAUDE.md"), ("local", "CLAUDE.local.md")]
)
def test_disable_removes_a_host_file_it_leaves_empty(
    root: Path, scope: str, host: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["enable", "--scope", scope]) == 0
    capsys.readouterr()
    assert main(["disable", "--scope", scope]) == 0
    assert not (root / host).exists()
    assert f"removed {host}" in capsys.readouterr().out


def _guide_commands() -> list[list[str]]:
    """Return the words after ``oo-ratchet`` of each command the guide spells out."""
    guide = resources.files("oo_ratchet.setup").joinpath("guide.md").read_text()
    blocks = re.findall(r"```bash\n(.*?)```", guide, re.DOTALL)
    spans = re.findall(
        r"`(oo-ratchet [^`]+)`", re.sub(r"```.*?```", "", guide, flags=re.DOTALL)
    )
    lines = [line for block in blocks for line in block.splitlines()] + spans
    return [shlex.split(line)[1:] for line in lines if "<" not in line]


def test_every_command_the_guide_names_runs(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    git_sandbox.write("app/__init__.py", "from __future__ import annotations\n")
    git_sandbox.write(
        "app/model.py", "from __future__ import annotations\n\nSIZE = 1\n"
    )
    git_sandbox.write(
        "pyproject.toml",
        '[tool.oo-ratchet.layers]\ndomain = ["app", "app.*"]\n'
        "[tool.oo-ratchet.goal.layers]\nallow = 0\n",
    )
    git_sandbox.commit("start")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    monkeypatch.chdir(git_sandbox.root)
    commands = _guide_commands()
    assert len(commands) >= 9
    for words in commands:
        real = ["app/" if word == "SRC" else word for word in words]
        assert main(real) in (0, 1), words


def test_disable_names_a_tracked_file_it_removes(
    git_sandbox: GitSandbox,
    root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git_sandbox.write(".gitignore", ".punt-labs/local/\nCLAUDE.local.md\n")
    assert main(["enable"]) == 0
    git_sandbox.run_git("add", "-f", "CLAUDE.local.md")
    capsys.readouterr()
    assert main(["disable", "--json"]) == 0
    captured = capsys.readouterr()
    assert not (root / "CLAUDE.local.md").exists()
    assert json.loads(captured.out)["not_ignored"] == ["CLAUDE.local.md"]
    assert "git would commit CLAUDE.local.md" in captured.err


def test_enable_inserts_above_a_code_block_that_never_closes(root: Path) -> None:
    host = root / "CLAUDE.md"
    host.write_text("@.punt-labs/biff/CLAUDE.md\n\n```\nopen\n")
    assert main(["enable", *PROJECT]) == 0
    assert host.read_text() == (f"@.punt-labs/biff/CLAUDE.md\n{LINE}\n\n```\nopen\n")


@pytest.mark.usefixtures("root")
def test_a_failed_check_ignore_counts_as_committable_and_is_logged(
    tmp_path_factory: pytest.TempPathFactory,
    private_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    stubs = tmp_path_factory.mktemp("stubs")
    git = stubs / "git"
    git.write_text(
        "#!/bin/sh\n"
        'for word in "$@"; do [ "$word" = check-ignore ] && exit 128; done\n'
        f'exec {program("git")} "$@"\n'
    )
    git.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stubs}:/usr/bin:/bin")
    assert main(["enable", "--json"]) == 0
    assert "CLAUDE.local.md" in json.loads(capsys.readouterr().out)["not_ignored"]
    log = private_home / ".punt-labs/oo-ratchet/logs/oo-ratchet.log"
    assert "git check-ignore exited 128" in log.read_text()


@pytest.mark.parametrize("scope", ["project", "local"])
def test_disable_removes_a_marker_that_is_a_dangling_link(
    root: Path, scope: str, capsys: pytest.CaptureFixture[str]
) -> None:
    home = (
        ".punt-labs/oo-ratchet" if scope == "project" else ".punt-labs/local/oo-ratchet"
    )
    assert main(["enable", "--scope", scope]) == 0
    marker = root / home / "enabled"
    marker.unlink()
    marker.symlink_to("gone")
    capsys.readouterr()
    assert main(["disable", "--scope", scope, "--json"]) == 0
    changed = json.loads(capsys.readouterr().out)["changed"]
    assert {"path": f"{home}/enabled", "change": "removed"} in changed
    assert not marker.is_symlink()


def test_a_line_without_the_dot_is_not_a_tool_import(root: Path) -> None:
    host = root / "CLAUDE.md"
    other = "@Xpunt-labs/other/CLAUDE.md\n"
    host.write_text(f"{other}end\n")
    assert main(["enable", *PROJECT]) == 0
    assert host.read_text() == f"{other}end\n{LINE}\n"
