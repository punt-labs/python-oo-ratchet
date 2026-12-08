"""The declared typer floor provides what the CLI uses.

``main`` catches ``typer.TyperException``, which typer added in 0.28.0. A floor
below it let an adopter keep an older typer; every usage error then crashed
with ``AttributeError`` and exited 1 instead of 2 (PL-1963).
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"
FIRST_WITH_TYPER_EXCEPTION = (0, 28, 0)


def _floor(name: str) -> tuple[int, ...]:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    for spec in project["dependencies"]:
        found = re.match(rf"{name}\s*>=\s*([0-9.]+)", spec)
        if found:
            parts = [int(part) for part in found.group(1).split(".")]
            return tuple(parts + [0] * (3 - len(parts)))
    raise AssertionError(f"{name} has no >= floor in {PYPROJECT}")


def test_the_typer_floor_has_typer_exception() -> None:
    assert _floor("typer") >= FIRST_WITH_TYPER_EXCEPTION
