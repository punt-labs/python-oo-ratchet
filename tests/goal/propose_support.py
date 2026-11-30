"""Shared pieces of the ``goal propose`` tests: the sandbox runner and constants."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self

from oo_ratchet.__main__ import main as dispatch
from tests.layers_repo import PYPROJECT, LayersRepo

if TYPE_CHECKING:
    import pytest

CAUSE = "layers:edge:kernel:app.service"
GOAL = "[tool.oo-ratchet.goal.layers]\nallow = 0\n"
KEY = "sk-test-not-a-real-key"
MARKER = "KERNEL_SOURCE_MARKER_91"


def plan_reply(*files: str) -> str:
    """Return a model reply with one step per file."""
    steps = [
        {"file": f, "change": f"edit {f}", "why": "to cut the edge"} for f in files
    ]
    return json.dumps({"steps": steps, "summary": "cut the kernel edge"})


class Propose:
    """Run ``goal propose`` through the real dispatcher and capture both streams."""

    _repo: LayersRepo
    _out: pytest.CaptureFixture[str]

    def __new__(cls, repo: LayersRepo, out: pytest.CaptureFixture[str]) -> Self:
        self = super().__new__(cls)
        self._repo = repo
        self._out = out
        return self

    def configure(self, llm: str = "") -> None:
        """Write a goal target and the ``llm`` table ``llm``."""
        body = f"{PYPROJECT}\n{GOAL}\n[tool.oo-ratchet.goal.llm]\n{llm}"
        self._repo.write("pyproject.toml", body)
        self._repo.write("src/app/kernel.py", f"import app.service\n# {MARKER}\n")

    @staticmethod
    def _aimed(args: tuple[str, ...]) -> list[str]:
        """Return ``args`` aimed at the kernel problem unless a cause is named."""
        return list(args) if "--cause" in args else [*args, "--cause", CAUSE]

    def run_relative(self, *args: str) -> tuple[int, str, str]:
        """Return the result of ``goal propose src/app``, typed from the repo root."""
        self._out.readouterr()
        code = dispatch(["goal", "propose", "src/app", *self._aimed(args)])
        captured = self._out.readouterr()
        return code, captured.out, captured.err

    def run(self, *args: str) -> tuple[int, str, str]:
        """Return the exit code, stdout and stderr of ``goal propose --cause ...``."""
        return self.whole(*self._aimed(args))

    def whole(self, *args: str) -> tuple[int, str, str]:
        """Return the result of ``goal propose`` exactly as given: no cause is added."""
        self._out.readouterr()
        code = dispatch(
            ["goal", "propose", str(self._repo.root / "src" / "app"), *args]
        )
        captured = self._out.readouterr()
        return code, captured.out, captured.err
