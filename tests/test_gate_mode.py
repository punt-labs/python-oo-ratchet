"""The ``mode`` setting: ``advise`` reports without failing, ``enforce`` is today."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from oo_ratchet.coupling.cli import main as coupling_main
from oo_ratchet.layers.cli import main as layers_main
from oo_ratchet.oo.cli import main as oo_main
from oo_ratchet.suppression.cli import main as suppression_main
from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

GATES: dict[str, Callable[[list[str] | None], int]] = {
    "oo": oo_main,
    "coupling": coupling_main,
    "suppressions": suppression_main,
    "layers": layers_main,
}
HEADER = "from __future__ import annotations\n\n"
# One regression per gate, made after a committed baseline.
BEFORE = {
    "oo": HEADER + "\n\nclass A:\n    def f(self) -> int:\n        return 1\n",
    "coupling": HEADER + '__all__ = ["x"]\n\nx = 1\n',
    "suppressions": HEADER + "x = 1\n",
}
AFTER = {
    "oo": HEADER
    + "\n\nclass A:\n    def f(self) -> int:\n        return 1\n\n"
    + "    def g(self, a: int, b: int, c: int, d: int, e: int, f: int) -> int:\n"
    + "        return a + b + c + d + e + f\n",
    "coupling": HEADER + '__all__ = ["x", "y", "z"]\n\nx = 1\ny = 2\nz = 3\n',
    "suppressions": HEADER + "x = 1  # noqa: E501\n",
}


def _pyproject(gate: str, mode: str | None) -> str:
    """Return a pyproject whose ``[tool.oo-ratchet.<gate>]`` carries ``mode``."""
    ring = 'domain = ["pkg.a"]\nentry = ["pkg.b"]\n' if gate == "layers" else ""
    set_mode = f"mode = {mode}\n" if mode is not None else ""
    return f"[tool.oo-ratchet.{gate}]\n{ring}{set_mode}"


def _argv(gate: str, base: str) -> list[str]:
    if gate == "layers":
        return ["src/pkg", "--check"]
    return ["src/pkg", "--check", "--base-ref", base, "--require-base"]


def _regressed(
    sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch, gate: str, mode: str | None
) -> str:
    """Commit a baseline, then a regression ``gate --check`` fails; return the base."""
    monkeypatch.chdir(sandbox.root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    sandbox.write("src/pkg/__init__.py", "")
    if gate == "layers":
        sandbox.write("pyproject.toml", _pyproject(gate, mode))
        sandbox.write("src/pkg/a.py", "import pkg.b\n")
        sandbox.write("src/pkg/b.py", "")
        return sandbox.commit("violation")
    sandbox.write("pyproject.toml", _pyproject(gate, None))
    sandbox.write("src/pkg/m.py", BEFORE[gate])
    sandbox.commit("source")
    assert GATES[gate](["src/pkg", "--update"]) == 0
    base = sandbox.commit("baseline")
    sandbox.write("pyproject.toml", _pyproject(gate, mode))
    sandbox.write("src/pkg/m.py", AFTER[gate])
    sandbox.commit("regress")
    return base


@pytest.mark.parametrize("gate", list(GATES))
class TestMode:
    """Every gate reads ``[tool.oo-ratchet.<gate>] mode``."""

    def test_default_still_fails(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, None)
        assert GATES[gate](_argv(gate, base)) == 1

    def test_enforce_fails(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, '"enforce"')
        assert GATES[gate](_argv(gate, base)) == 1

    def test_advise_prints_the_report_and_exits_zero(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, '"advise"')
        capsys.readouterr()
        assert GATES[gate](_argv(gate, base)) == 0
        assert "FAIL" in capsys.readouterr().out

    @pytest.mark.parametrize("bad", ['"warn"', "true", '""'])
    def test_bad_value_exits_two(
        self,
        gate: str,
        bad: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, bad)
        capsys.readouterr()
        assert GATES[gate](_argv(gate, base)) == 2
        assert "mode" in capsys.readouterr().err


def test_advise_does_not_soften_a_refused_write(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused write still exits 1: advise only softens a ``--check`` verdict."""
    _regressed(git_sandbox, monkeypatch, "suppressions", '"advise"')
    assert suppression_main(["src/pkg", "--update"]) == 1
