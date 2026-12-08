"""Regressions from PR #1 review: push tripwire on every gate, scoped updates."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

_SRC = (
    "from __future__ import annotations\n\n\n"
    "class Thing:\n"
    "    def __new__(cls) -> Thing:\n"
    "        return super().__new__(cls)\n\n"
    "    def name(self) -> str:\n"
    '        return "thing"\n'
)


def _adopt(sandbox: GitSandbox) -> str:
    """Commit a tree with no source, then the adoption commit with source + baselines.

    Points ``origin/main`` at the adoption tip and returns the pre-adoption sha.
    """
    sandbox.write("README.md", "pre-adoption\n")
    pre = sandbox.commit("pre-adoption")
    sandbox.write("src/pkg/__init__.py", "")
    sandbox.write("src/pkg/thing.py", _SRC)
    assert (
        main(["oo", "rebaseline", "src/pkg", "--reason", "seed", "--allow-ci-write"])
        == 0
    )
    assert main(["suppressions", "update", "src/pkg", "--allow-ci-write"]) == 0
    adoption = sandbox.commit("adoption")
    sandbox.run_git("update-ref", "refs/remotes/origin/main", adoption)
    return pre


@pytest.mark.parametrize(
    ("gate", "extra"),
    [
        ("oo", ["--allow-no-improvement"]),
        ("suppressions", []),
    ],
)
def test_push_tripwire_passes_only_the_adoption_merge(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    gate: str,
    extra: list[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    pre = _adopt(git_sandbox)
    args = [gate, "check", "src/pkg", "--base-ref", pre, "--require-base", *extra]
    assert main(args) == 1
    assert main([*args, "--tripwire"]) == 0


@pytest.mark.parametrize(
    ("gate", "baseline"),
    [
        ("oo", ".punt-labs/oo-ratchet/oo-baseline.json"),
        ("coupling", ".punt-labs/oo-ratchet/coupling-baseline.json"),
    ],
)
def test_scoped_update_keeps_rows_of_other_modified_files(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    gate: str,
    baseline: str,
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write("src/pkg/__init__.py", "")
    git_sandbox.write("src/pkg/a.py", _SRC)
    git_sandbox.write("src/pkg/b.py", _SRC)
    seed = ["rebaseline", "src/pkg", "--reason", "seed", "--allow-ci-write"]
    assert main([gate, *seed]) == 0
    base = git_sandbox.commit("base")
    git_sandbox.write("src/pkg/a.py", _SRC + "# edited\n")
    git_sandbox.write("src/pkg/b.py", _SRC + "# edited\n")
    args = ["update", "src/pkg/a.py", "--base-ref", base, "--allow-ci-write"]
    main([gate, *args])
    assert "src/pkg/b.py" in (Path(git_sandbox.root) / baseline).read_text()
