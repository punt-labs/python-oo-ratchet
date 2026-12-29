"""``oo-ratchet enable`` and ``disable`` through the CLI, in a real git repository."""

from __future__ import annotations

import json
import subprocess
import tarfile
import zipfile
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from tests.programs import program

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

PROJECT = ("--scope", "project")
ENABLE = ("enable", *PROJECT)
DISABLE = ("disable", *PROJECT)

HOME = ".punt-labs/oo-ratchet"
GUIDE = f"{HOME}/CLAUDE.md"
MARKER = f"{HOME}/enabled"
RECORD = f"{HOME}/granted.json"
SETTINGS = ".claude/settings.json"
LINE = "@.punt-labs/oo-ratchet/CLAUDE.md"
BETWEEN = (
    "@.punt-labs/biff/CLAUDE.md\n@.punt-labs/quarry/CLAUDE.md\nend\n",
    f"@.punt-labs/biff/CLAUDE.md\n{LINE}\n@.punt-labs/quarry/CLAUDE.md\nend\n",
)


@pytest.fixture
def root(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a fresh repository, made the working directory."""
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox.root


def _snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    """Return every file outside ``.git`` with its bytes and modification time."""
    return {
        str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


@pytest.mark.parametrize(
    "original",
    [
        b"# Mine\n",
        b"# Mine\r\n\r\nText\r\n",
        b"@.punt-labs/biff/CLAUDE.md\n@.punt-labs/vox/CLAUDE.md\n\n## More\n",
        b"latin-1 \xe9\n",
        b"",
    ],
)
def test_enable_then_disable_returns_claude_md_to_its_bytes(
    root: Path, original: bytes
) -> None:
    (root / "CLAUDE.md").write_bytes(original)
    assert main([*ENABLE]) == 0
    assert (root / "CLAUDE.md").read_bytes() != original
    assert main([*DISABLE]) == 0
    host = root / "CLAUDE.md"
    if original:
        assert host.read_bytes() == original
    else:  # a host file left empty is removed
        assert not host.exists()
    assert not (root / MARKER).exists()
    assert (root / GUIDE).is_file()


@pytest.mark.parametrize("verb", ["enable", "disable"])
def test_a_second_run_changes_nothing(
    root: Path, verb: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / "CLAUDE.md").write_bytes(b"# Mine\n")
    assert main([*ENABLE]) == 0
    assert main([verb, *PROJECT]) == 0
    before = _snapshot(root)
    capsys.readouterr()
    assert main([verb, *PROJECT]) == 0
    assert _snapshot(root) == before
    assert "nothing changed" in capsys.readouterr().out


def test_disable_where_never_enabled_writes_nothing(root: Path) -> None:
    assert main([*DISABLE]) == 0
    assert _snapshot(root) == {}


def test_enable_creates_claude_md_from_a_subdirectory(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (root / "src").mkdir()
    monkeypatch.chdir(root / "src")
    assert main([*ENABLE]) == 0
    assert (root / "CLAUDE.md").read_bytes() == f"{LINE}\n".encode()


def test_enable_refresh_replaces_an_out_of_date_guide(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([*ENABLE]) == 0
    (root / GUIDE).write_text("old\n")
    capsys.readouterr()
    assert main([*ENABLE, "--refresh"]) == 0
    packaged = resources.files("oo_ratchet.setup").joinpath("guide.md")
    assert (root / GUIDE).read_bytes() == packaged.read_bytes()
    assert f"updated {GUIDE}" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        BETWEEN,
        ("@.punt-labs/biff/CLAUDE.md\nend", f"@.punt-labs/biff/CLAUDE.md\n{LINE}\nend"),
        ("no newline", f"no newline\n{LINE}\n"),
        (f"```text\n{LINE}\n```\n", f"```text\n{LINE}\n```\n{LINE}\n"),
    ],
)
def test_the_import_line_takes_its_sorted_top_level_place(
    root: Path, host: str, expected: str
) -> None:
    (root / "CLAUDE.md").write_bytes(host.encode())
    assert main([*ENABLE]) == 0
    assert (root / "CLAUDE.md").read_bytes() == expected.encode()


@pytest.mark.usefixtures("root")
def test_json_names_what_changed_and_what_to_commit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([*ENABLE, "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True
    assert report["enabled"] is True
    assert report["commit"] == [GUIDE, MARKER, "CLAUDE.md", RECORD, SETTINGS]
    assert report["changed"][0] == {"path": GUIDE, "change": "created"}
    assert main(["--json", *DISABLE]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["enabled"] is False
    assert report["changed"] == [
        {"path": path, "change": "removed"}
        for path in ("CLAUDE.md", SETTINGS, RECORD, MARKER)
    ]


@pytest.mark.parametrize("verb", ["enable", "disable"])
def test_outside_a_git_repository_is_an_input_error(
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    verb: str,
) -> None:
    outside = tmp_path_factory.mktemp("outside")
    monkeypatch.chdir(outside)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(outside.parent))
    assert main([verb, *PROJECT, "--json"]) == 2
    captured = capsys.readouterr()
    assert "oo-ratchet: error: not inside a git repository" in captured.err
    assert "not inside a git repository" in json.loads(captured.out)["error"]
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("fault", ["unreadable", "read-only", "open fence"])
def test_a_claude_md_that_cannot_take_the_line_changes_nothing(
    root: Path, fault: str, capsys: pytest.CaptureFixture[str]
) -> None:
    host = root / "CLAUDE.md"
    if fault == "unreadable":
        host.mkdir()
    else:
        host.write_bytes(b"```\n" if fault == "open fence" else b"# Mine\n")
    if fault == "read-only":
        host.chmod(0o444)
    assert main([*ENABLE]) == 2
    err = capsys.readouterr().err
    assert "oo-ratchet: error: " in err
    assert "CLAUDE.md" in err
    assert "nothing was changed" in err
    assert not (root / HOME).exists()


def test_a_failed_step_names_the_steps_already_done(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / "CLAUDE.md").write_bytes(b"# Mine\n")
    assert main([*ENABLE]) == 0
    capsys.readouterr()
    (root / HOME).chmod(0o555)  # the marker cannot be removed
    try:
        assert main([*DISABLE]) == 2
    finally:
        (root / HOME).chmod(0o755)
    assert "already done: updated CLAUDE.md" in capsys.readouterr().err


def test_a_linked_claude_md_stays_a_link(root: Path) -> None:
    (root / "AGENTS.md").write_bytes(b"# Mine\n")
    (root / "CLAUDE.md").symlink_to("AGENTS.md")
    assert main([*ENABLE]) == 0
    assert (root / "CLAUDE.md").is_symlink()
    assert (root / "AGENTS.md").read_bytes() == f"# Mine\n{LINE}\n".encode()


def test_the_guide_ships_in_the_wheel_and_the_sdist(tmp_path: Path) -> None:
    subprocess.run(
        [program("uv"), "build", "--out-dir", str(tmp_path)],
        cwd=Path(__file__).parents[2],
        check=True,
        capture_output=True,
    )
    with zipfile.ZipFile(next(tmp_path.glob("*.whl"))) as wheel:
        assert "oo_ratchet/setup/guide.md" in wheel.namelist()
    with tarfile.open(next(tmp_path.glob("*.tar.gz"))) as sdist:
        names = sdist.getnames()
    assert any(n.endswith("src/oo_ratchet/setup/guide.md") for n in names)
