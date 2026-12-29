"""The lock files ``enable`` and ``disable`` take never show up as new files."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow


@pytest.mark.parametrize("scope", ["local", "project"])
def test_git_ignores_the_lock_file(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch, scope: str
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    assert main(["enable", "--scope", scope]) == 0
    assert main(["disable", "--scope", scope]) == 0
    assert main(["enable", "--scope", scope]) == 0
    status = git_sandbox.run_git("status", "--porcelain", "--untracked-files=all")
    assert "punt-import.lock" not in status
    exclude = (git_sandbox.root / ".git/info/exclude").read_text()
    assert exclude.count(".*.punt-import.lock") == 1
    assert not (git_sandbox.root / ".gitignore").exists()
