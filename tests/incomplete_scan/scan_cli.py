"""Run the real ``oo-ratchet`` entry point on a committed fixture package.

The incomplete-scan tests (PL-1822) each build a package in a real git
repository, run one gate through ``oo_ratchet.__main__.main`` and read its exit
code and everything it printed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main as dispatch

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from tests.conftest import GitSandbox

CLEAN = "from __future__ import annotations\n"


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    """Run ``oo-ratchet *argv``; return the exit code and stdout plus stderr."""
    capsys.readouterr()
    code = dispatch(list(argv))
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def commit(git_sandbox: GitSandbox, files: dict[str, str]) -> Path:
    """Write and commit ``files``; return the repository root."""
    for rel, text in files.items():
        git_sandbox.write(rel, text)
    git_sandbox.commit("fixture")
    return git_sandbox.root
