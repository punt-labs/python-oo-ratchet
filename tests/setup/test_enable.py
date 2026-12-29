"""``oo-ratchet enable`` and ``disable`` through the CLI, in a real git repository."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from tests.conftest import GitSandbox

LINE = "@.punt-labs/oo-ratchet/CLAUDE.md"


def test_enable_deposits_the_guide_the_marker_and_the_import(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    root: Path = git_sandbox.root
    (root / "CLAUDE.md").write_bytes(b"# Mine\n")
    monkeypatch.chdir(root)
    assert main(["enable"]) == 0
    assert (root / ".punt-labs/oo-ratchet/enabled").is_file()
    assert (root / ".punt-labs/oo-ratchet/CLAUDE.md").is_file()
    assert (root / "CLAUDE.md").read_bytes() == f"# Mine\n{LINE}\n".encode()
