"""Keep every setup test away from the real Claude Code."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

_STUB = """#!/bin/sh
printf '%s|%s\\n' "$PWD" "$*" >> "$CLAUDE_STUB/calls"
if [ "$2" = list ]; then
    cat "$CLAUDE_STUB/list" 2>/dev/null || printf '[]'
    exit 0
fi
cat "$CLAUDE_STUB/says" 2>/dev/null
exit "$(cat "$CLAUDE_STUB/code" 2>/dev/null || printf 0)"
"""


@pytest.fixture(autouse=True)
def claude_stub(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Put a scripted ``claude`` first on PATH; return the directory that drives it.

    ``list``, ``says`` and ``code`` there set what it lists, prints and exits
    with; ``calls`` records each run's directory and arguments.
    """
    stub = tmp_path_factory.mktemp("claude")
    program = stub / "claude"
    program.write_text(_STUB)
    program.chmod(0o755)
    monkeypatch.setenv("CLAUDE_STUB", str(stub))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(stub / "config"))
    monkeypatch.setenv("PATH", f"{stub}{os.pathsep}{os.environ['PATH']}")
    return stub
