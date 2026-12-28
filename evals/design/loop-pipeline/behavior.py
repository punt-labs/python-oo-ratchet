"""The late-fee contract of this case is the one too-visible states."""

from __future__ import annotations

import runpy
from pathlib import Path

runpy.run_path(
    str(Path(__file__).parents[1] / "too-visible" / "behavior.py"), run_name="__main__"
)
