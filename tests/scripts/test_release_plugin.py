"""`punt release` swaps the plugin to its production name, then restores it.

The scripts are punt-kit's, copied verbatim into every plugin repository. Each
test builds a throwaway git repository at a dev commit (the plugin named
`oo-ratchet-dev`, a `-dev` twin of every production command), runs a script in
it, and reads the result back from git.

The dev commit is built from this repository's production commands, not copied,
because the tagged release commit is itself the swapped state: it has the
production name and no `-dev` files, and these tests must pass there too.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.programs import program

ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST = Path("plugin") / ".claude-plugin" / "plugin.json"


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        [program("git"), "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def _production_commands() -> list[str]:
    """The production command files of this repository's plugin."""
    names = (p.name for p in (ROOT / "plugin" / "commands").iterdir())
    return sorted(n for n in names if not n.endswith("-dev.md"))


def _twin(name: str) -> str:
    return name.removesuffix(".md") + "-dev.md"


def _dev_commands() -> list[str]:
    return sorted(_twin(n) for n in _production_commands())


def _name(repo: Path, ref: str = "HEAD") -> str:
    return str(json.loads(_git(repo, "show", f"{ref}:{MANIFEST}"))["name"])


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository at a dev commit built from the production commands."""
    shutil.copytree(
        ROOT / "plugin", tmp_path / "plugin", ignore=shutil.ignore_patterns("*-dev.md")
    )
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts")
    manifest = tmp_path / MANIFEST
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["name"] = "oo-ratchet-dev"
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    commands = tmp_path / "plugin" / "commands"
    for name in _production_commands():
        (commands / _twin(name)).write_text(
            (commands / name).read_text(encoding="utf-8"), encoding="utf-8"
        )
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "dev state")
    return tmp_path


def _run(repo: Path, script: str) -> None:
    subprocess.run(
        [program("bash"), str(repo / "scripts" / script)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )


def test_the_fixture_is_a_dev_commit_with_a_twin_of_every_command(repo: Path) -> None:
    assert _name(repo) == "oo-ratchet-dev"
    tracked = _git(repo, "ls-files", "plugin/commands").split()
    assert len(_production_commands()) > 1
    assert tracked == [
        f"plugin/commands/{n}" for n in sorted(_production_commands() + _dev_commands())
    ]


def test_the_release_script_swaps_to_the_prod_name_and_drops_dev_commands(
    repo: Path,
) -> None:
    _run(repo, "release-plugin.sh")
    assert _name(repo) == "oo-ratchet"
    tracked = _git(repo, "ls-files", "plugin/commands").split()
    assert tracked == [f"plugin/commands/{n}" for n in _production_commands()]


def test_the_restore_script_brings_the_dev_name_and_commands_back(
    repo: Path,
) -> None:
    _run(repo, "release-plugin.sh")
    _run(repo, "restore-dev-plugin.sh")
    staged = _git(repo, "diff", "--cached", "--name-only").split()
    assert staged == [
        "plugin/.claude-plugin/plugin.json",
        *(f"plugin/commands/{n}" for n in _dev_commands()),
    ]
    restored = json.loads(_git(repo, "show", f":{MANIFEST}"))
    assert restored["name"] == "oo-ratchet-dev"
