"""Only ``enable --refresh`` rewrites a deposited guide."""

from __future__ import annotations

from importlib import resources
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

GUIDES = {
    "local": ".punt-labs/local/oo-ratchet/CLAUDE.md",
    "project": ".punt-labs/oo-ratchet/CLAUDE.md",
}


@pytest.fixture
def root(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a fresh repository, made the working directory."""
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox.root


def _packaged() -> bytes:
    return resources.files("oo_ratchet.setup").joinpath("guide.md").read_bytes()


@pytest.mark.parametrize("scope", ["local", "project"])
def test_enable_keeps_an_older_guide_and_refresh_rewrites_it(
    root: Path, scope: str, capsys: pytest.CaptureFixture[str]
) -> None:
    guide = root / GUIDES[scope]
    words = ["enable", "--scope", scope]
    assert main(words) == 0
    guide.write_bytes(b"old\n")
    assert main(words) == 0
    assert guide.read_bytes() == b"old\n"
    capsys.readouterr()
    assert main([*words, "--refresh"]) == 0
    assert guide.read_bytes() == _packaged()
    assert f"updated {GUIDES[scope]}" in capsys.readouterr().out
    assert main([*words, "--refresh"]) == 0
    assert "nothing changed" in capsys.readouterr().out


def test_a_local_refresh_leaves_the_project_guide_and_names_its_command(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["enable", "--scope", "project"]) == 0
    (root / GUIDES["project"]).write_bytes(b"old\n")
    capsys.readouterr()
    assert main(["enable", "--refresh"]) == 0
    assert (root / GUIDES["project"]).read_bytes() == b"old\n"
    assert "enable --scope project --refresh" in capsys.readouterr().out
