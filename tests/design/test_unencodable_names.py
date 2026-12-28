"""A file name that is not UTF-8 is printed escaped, never a crash."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main

_NAME = os.fsdecode(b"caf\xe9.py")
_SOURCE = "def f(a: int, b: int, c: int) -> int:\n    return a + b + c\n"


@pytest.fixture
def package(tmp_path: Path) -> Path:
    """Return a package holding one module whose name is not UTF-8."""
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "__init__.py").write_text("")
    (root / _NAME).write_text(_SOURCE)
    return root


def test_the_text_report_escapes_the_name(
    package: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["design", "list", str(package)]) == 0
    assert "caf\\udce9" in capsys.readouterr().out


def test_the_json_report_stays_valid(
    package: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["design", "list", str(package), "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["findings"]
    assert any(_NAME in finding["path"] for finding in found)
