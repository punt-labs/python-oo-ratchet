"""``oo-ratchet enable`` never writes through a link that leaves the repository."""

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
    "target", ["nodir/../../{name}/x.md", "../{name}/nowhere/../x.md"]
)
def test_a_dangling_link_that_ends_inside_keeps_working(
    root: Path, target: str
) -> None:
    (root / "CLAUDE.md").symlink_to(target.format(name=root.name))
    assert main(["enable", *PROJECT]) == 0
    assert (root / "x.md").is_file()


def test_a_file_reached_only_by_resolving_the_link_keeps_its_text(root: Path) -> None:
    (root / "AGENTS.md").write_text("# Mine\n")
    (root / "CLAUDE.md").symlink_to("missing/../AGENTS.md")
    assert main(["enable", *PROJECT]) == 0
    assert (root / "AGENTS.md").read_text().startswith("# Mine\n")
