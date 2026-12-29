"""``enable`` and ``disable`` never write through a link that leaves the repository."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

PROJECT = ("--scope", "project")


@pytest.fixture
def root(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a fresh repository, made the working directory."""
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox.root


@pytest.fixture
def outside(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Return a directory in no repository of the test."""
    return tmp_path_factory.mktemp("outside")


def _tree(*tops: Path) -> dict[str, bytes]:
    """Return every file under ``tops`` outside ``.git`` with its bytes."""
    return {
        str(path): path.read_bytes()
        for top in tops
        for path in top.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(top).parts
    }


@pytest.mark.parametrize(
    ("scope", "link"),
    [
        ("project", "CLAUDE.md"),
        ("local", "CLAUDE.local.md"),
        ("project --refresh", ".punt-labs/oo-ratchet/CLAUDE.md"),
        ("project", ".CLAUDE.md.punt-import.lock"),
    ],
)
def test_a_file_linked_outside_is_refused_and_nothing_is_written(
    root: Path,
    outside: Path,
    scope: str,
    link: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = outside / "theirs"
    target.write_bytes(b"# Theirs\n")
    (root / link).parent.mkdir(parents=True, exist_ok=True)
    (root / link).symlink_to(target)
    before = _tree(root, outside)
    assert main(["enable", "--scope", *scope.split()]) == 2
    err = capsys.readouterr().err
    assert f"{link} is a symbolic link" in err
    assert str(target) in err
    assert "nothing was changed" in err
    assert _tree(root, outside) == before


def test_a_dangling_link_outside_creates_nothing(root: Path, outside: Path) -> None:
    (root / "CLAUDE.md").symlink_to(outside / "new")
    assert main(["enable", *PROJECT]) == 2
    assert not (outside / "new").exists()
    assert not (root / ".punt-labs").exists()


def test_a_directory_linked_outside_is_named(
    root: Path, outside: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / ".punt-labs").symlink_to(outside)
    assert main(["enable", *PROJECT]) == 2
    err = capsys.readouterr().err
    assert ".punt-labs is a symbolic link" in err
    assert str(outside) in err
    assert _tree(outside) == {}
    assert not (root / "CLAUDE.md").exists()


def test_a_directory_linked_inside_keeps_working(root: Path) -> None:
    (root / "shared").mkdir()
    (root / ".punt-labs").symlink_to("shared")
    assert main(["enable", *PROJECT]) == 0
    assert (root / "shared/oo-ratchet/enabled").is_file()


@pytest.mark.parametrize(
    "target",
    [
        "../o.md",
        "nodir/../../o.md",
        "up/../o.md",
        "nodir/../up/o.md",
        "d/../../o.md",
        "../{name}/../o.md",
    ],
)
def test_a_dangling_link_that_ends_outside_is_refused(
    root: Path, target: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / "d").mkdir()
    (root / "up").symlink_to("..")
    (root / "CLAUDE.md").symlink_to(target.format(name=root.name))
    assert main(["enable", *PROJECT]) == 2
    assert "leads outside the repository" in capsys.readouterr().err
    assert not (root / ".punt-labs").exists()


@pytest.mark.parametrize(
    "target",
    [
        "missing/../AGENTS.md",
        "nodir/../../{name}/x.md",
        "../{name}/nowhere/../x.md",
        "nodir/..",
    ],
)
def test_a_broken_link_cannot_be_written(
    root: Path, target: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / "AGENTS.md").write_text("# Mine\n")
    shown = target.format(name=root.name)
    (root / "CLAUDE.md").symlink_to(shown)
    before = _tree(root)
    assert main(["enable", *PROJECT]) == 2
    err = capsys.readouterr().err
    assert f"CLAUDE.md is a broken link to {shown}" in err
    assert "nothing was changed" in err
    assert _tree(root) == before
    assert not (root / ".punt-labs").exists()


def test_a_link_to_a_file_not_yet_there_is_written_through(root: Path) -> None:
    (root / ".claude").mkdir()
    (root / "shared").mkdir()
    (root / ".claude/settings.json").symlink_to("../shared/settings.json")
    assert main(["enable", *PROJECT]) == 0
    assert (root / ".claude/settings.json").is_symlink()
    assert (root / "shared/settings.json").is_file()


@pytest.mark.parametrize("host", ["CLAUDE.md", ".claude/settings.json"])
def test_disable_leaves_a_broken_link_and_the_file_behind_it(
    root: Path, host: str
) -> None:
    assert main(["enable", *PROJECT]) == 0
    behind = (root / host).parent / "behind"
    behind.write_bytes((root / host).read_bytes())
    (root / host).unlink()
    (root / host).symlink_to("missing/../behind")
    held = behind.read_bytes()
    assert main(["disable", *PROJECT]) == 0
    assert behind.read_bytes() == held
    assert (root / host).is_symlink()
    assert not (root / ".punt-labs/oo-ratchet/enabled").exists()


def _moved_outside(root: Path, outside: Path, path: str) -> Path:
    """Move ``path`` out of the repository, leave a link, and return its target."""
    target = outside / "theirs"
    if (root / path).exists():
        (root / path).rename(target)
    else:
        target.write_bytes(b"")
    (root / path).symlink_to(target)
    return target


@pytest.mark.parametrize(
    ("scope", "link"),
    [
        ("project", "CLAUDE.md"),
        ("local", "CLAUDE.local.md"),
        ("project", ".claude/settings.json"),
        ("local", ".claude/settings.local.json"),
        ("project", ".punt-labs"),
        ("project", ".CLAUDE.md.punt-import.lock"),
    ],
)
def test_disable_refuses_a_link_outside_and_writes_nothing(
    root: Path,
    outside: Path,
    scope: str,
    link: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["enable", "--scope", scope]) == 0
    (root / ".CLAUDE.md.punt-import.lock").unlink(missing_ok=True)
    target = _moved_outside(root, outside, link)
    before = _tree(root, outside)
    capsys.readouterr()
    assert main(["disable", "--scope", scope]) == 2
    err = capsys.readouterr().err
    assert f"{link} is a symbolic link that leads outside the repository" in err
    assert str(target) in err
    assert "nothing was changed" in err
    assert _tree(root, outside) == before


def test_disable_removes_a_marker_linked_outside_and_keeps_its_target(
    root: Path, outside: Path
) -> None:
    assert main(["enable", *PROJECT]) == 0
    marker = ".punt-labs/oo-ratchet/enabled"
    target = _moved_outside(root, outside, marker)
    assert main(["disable", *PROJECT]) == 0
    assert not (root / marker).is_symlink()
    assert target.is_file()


def test_disable_writes_through_a_link_that_stays_inside(root: Path) -> None:
    (root / "AGENTS.md").write_text("# Mine\n")
    (root / "CLAUDE.md").symlink_to("AGENTS.md")
    assert main(["enable", *PROJECT]) == 0
    assert (root / "AGENTS.md").read_text() != "# Mine\n"
    assert main(["disable", *PROJECT]) == 0
    assert (root / "CLAUDE.md").is_symlink()
    assert (root / "AGENTS.md").read_text() == "# Mine\n"


def test_disable_refuses_settings_linked_outside_though_nothing_would_change(
    root: Path, outside: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / ".claude").symlink_to(outside)
    assert main(["disable", *PROJECT]) == 2
    assert ".claude is a symbolic link" in capsys.readouterr().err
    assert _tree(root, outside) == {}


def test_disable_names_a_broken_link_at_a_marker_it_has_to_write(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["enable", *PROJECT]) == 0
    marker = root / ".punt-labs/local/oo-ratchet/disabled"
    marker.parent.mkdir(parents=True)
    marker.symlink_to("missing/../stray")
    before = _tree(root)
    capsys.readouterr()
    assert main(["disable"]) == 2
    assert "is a broken link to missing/../stray" in capsys.readouterr().err
    assert _tree(root) == before
