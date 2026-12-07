"""The test helper that names a program by its full path."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.programs import program


def _tool(directory: Path) -> Path:
    """Write an executable ``tool`` script in ``directory`` and return its path."""
    directory.mkdir(parents=True)
    path = directory / "tool"
    path.write_text("#!/bin/sh\necho tool\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_a_relative_path_match_is_returned_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = _tool(tmp_path / "bin")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", "bin")

    found = program("tool")

    assert Path(found).is_absolute()
    assert Path(found).samefile(tool)


def test_a_relative_match_in_a_given_env_is_returned_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = _tool(tmp_path / "bin")
    monkeypatch.chdir(tmp_path)

    found = program("tool", env={"PATH": "bin"})

    assert Path(found).is_absolute()
    assert Path(found).samefile(tool)


def test_a_missing_program_raises_as_subprocess_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(FileNotFoundError, match="tool is not on PATH"):
        program("tool")
