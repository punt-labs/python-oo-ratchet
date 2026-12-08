"""How the git runner finds the program it starts."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from oo_ratchet.core.adapters.gitprocess import run_bytes, run_text

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _program(path: Path, says: str) -> None:
    """Write an executable shell script at ``path`` that prints ``says``."""
    path.parent.mkdir(parents=True)
    path.write_text(f"#!/bin/sh\necho {says}\n", encoding="utf-8")
    path.chmod(0o755)


def _relative_path_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put a relative ``bin`` first on PATH, valid only from the invoking directory.

    The invoking directory holds ``bin/tool``; the child's directory does not, and
    an absolute PATH entry after it holds another ``tool``. Returns the child's
    directory.
    """
    invoker = tmp_path / "invoker"
    _program(invoker / "bin" / "tool", "relative")
    _program(tmp_path / "absolute" / "tool", "absolute")
    child = tmp_path / "child"
    child.mkdir()
    monkeypatch.chdir(invoker)
    monkeypatch.setenv("PATH", os.pathsep.join(["bin", str(tmp_path / "absolute")]))
    return child


def test_text_run_finds_the_program_from_the_childs_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    child = _relative_path_first(tmp_path, monkeypatch)

    done = run_text(["tool"], cwd=child, timeout=10)

    assert done.stdout == "absolute\n"


def test_bytes_run_finds_the_program_from_the_childs_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    child = _relative_path_first(tmp_path, monkeypatch)

    done = run_bytes(["tool"], cwd=child, timeout=10)

    assert done.stdout == b"absolute\n"


def test_a_relative_entry_valid_only_from_the_child_comes_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _program(tmp_path / "absolute" / "tool", "absolute")
    child = tmp_path / "child"
    _program(child / "bin" / "tool", "child")
    invoker = tmp_path / "invoker"
    invoker.mkdir()
    monkeypatch.chdir(invoker)
    monkeypatch.setenv("PATH", os.pathsep.join(["bin", str(tmp_path / "absolute")]))

    done = run_text(["tool"], cwd=child, timeout=10)

    assert done.stdout == "child\n"


def test_the_callers_env_path_is_the_one_searched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _program(tmp_path / "parent" / "tool", "parent")
    _program(tmp_path / "given" / "tool", "given")
    monkeypatch.setenv("PATH", str(tmp_path / "parent"))

    done = run_text(
        ["tool"], cwd=tmp_path, timeout=10, env={"PATH": str(tmp_path / "given")}
    )

    assert done.stdout == "given\n"


def test_neither_runner_passes_the_callers_stdin_on(tmp_path: Path) -> None:
    """A child reads /dev/null, not the stdin of the process that started it."""
    _program(tmp_path / "bin" / "count", "x")
    (tmp_path / "bin" / "count").write_text("#!/bin/sh\nwc -c | tr -d ' '\n")
    count = str(tmp_path / "bin" / "count")
    read_end, write_end = os.pipe()
    os.write(write_end, b"waiting input")
    os.close(write_end)
    saved = os.dup(0)
    os.dup2(read_end, 0)
    try:
        as_text = run_text([count], cwd=tmp_path, timeout=10)
        as_bytes = run_bytes([count], cwd=tmp_path, timeout=10)
    finally:
        os.dup2(saved, 0)
        os.close(saved)
        os.close(read_end)
    assert as_text.stdout == "0\n"
    assert as_bytes.stdout == b"0\n"
