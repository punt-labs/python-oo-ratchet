"""`punt release` swaps the plugin to its production name, then restores it.

The scripts are punt-kit's, copied verbatim into every plugin repository. Each
test builds a throwaway git repository holding this repository's real plugin
and scripts, runs a script in it, and reads the result back from git.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST = Path("plugin") / ".claude-plugin" / "plugin.json"


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def _commands(repo: Path, *, dev: bool) -> list[str]:
    """The command files of the repository's plugin, the dev twins or the rest."""
    names = (p.name for p in (repo / "plugin" / "commands").iterdir())
    return sorted(n for n in names if n.endswith("-dev.md") == dev)


def _name(repo: Path, ref: str = "HEAD") -> str:
    return str(json.loads(_git(repo, "show", f"{ref}:{MANIFEST}"))["name"])


def _make_dev_state(repo: Path) -> None:
    """Put a copy of the plugin into dev state: -dev name and -dev twins.

    The release tree is already prod, which the release script rejects, so the
    fixture derives the dev state explicitly rather than reading it from ROOT.
    """
    manifest = repo / MANIFEST
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if not data["name"].endswith("-dev"):
        data["name"] = f"{data['name']}-dev"
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    commands = repo / "plugin" / "commands"
    for path in sorted(commands.glob("*.md")):
        if path.name.endswith("-dev.md"):
            continue
        text = path.read_text(encoding="utf-8")
        twin = text.replace("description: ", "description: [dev] ", 1)
        path.with_name(f"{path.stem}-dev.md").write_text(twin, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository at a dev commit: the real plugin and scripts, committed."""
    shutil.copytree(ROOT / "plugin", tmp_path / "plugin")
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts")
    _make_dev_state(tmp_path)
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "dev state")
    return tmp_path


def _run(repo: Path, script: str) -> None:
    subprocess.run(
        ["bash", str(repo / "scripts" / script)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )


def test_the_plugin_is_in_the_dev_namespace_on_main(repo: Path) -> None:
    assert _name(repo) == "oo-ratchet-dev"
    assert len(_commands(repo, dev=True)) == len(_commands(repo, dev=False)) > 1


def test_the_release_script_swaps_to_the_prod_name_and_drops_dev_commands(
    repo: Path,
) -> None:
    _run(repo, "release-plugin.sh")
    assert _name(repo) == "oo-ratchet"
    tracked = _git(repo, "ls-files", "plugin/commands").split()
    assert tracked == [f"plugin/commands/{n}" for n in _commands(repo, dev=False)]


def test_the_restore_script_brings_the_dev_name_and_commands_back(
    repo: Path,
) -> None:
    _run(repo, "release-plugin.sh")
    _run(repo, "restore-dev-plugin.sh")
    staged = _git(repo, "diff", "--cached", "--name-only").split()
    assert staged == [
        "plugin/.claude-plugin/plugin.json",
        *(f"plugin/commands/{n}" for n in _commands(repo, dev=True)),
    ]
    restored = json.loads(_git(repo, "show", f":{MANIFEST}"))
    assert restored["name"] == "oo-ratchet-dev"
