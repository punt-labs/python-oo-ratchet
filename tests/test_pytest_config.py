"""A misspelled marker fails the run instead of quietly selecting nothing."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow

_ROOT = Path(__file__).resolve().parents[1]


def test_an_unregistered_marker_fails_the_run(tmp_path: Path) -> None:
    sample = tmp_path / "test_sample.py"
    sample.write_text(
        "import pytest\n\n\n@pytest.mark.slwo\ndef test_x() -> None:\n    pass\n",
        encoding="utf-8",
    )
    # The caller's options could supply the flag, or turn the warning fatal.
    env = {
        name: value
        for name, value in os.environ.items()
        if name not in {"PYTEST_ADDOPTS", "PYTHONWARNINGS"}
    }
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            str(_ROOT / "pyproject.toml"),
            "--rootdir",
            str(tmp_path),
            "--basetemp",
            str(tmp_path / "base"),
            "-p",
            "no:cacheprovider",
            str(sample),
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert done.returncode != 0, done.stdout
    assert "'slwo' not found in `markers`" in done.stdout, done.stdout
