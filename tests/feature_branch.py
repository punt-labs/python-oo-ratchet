"""A feature branch of a throwaway repository, driven through one gate."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    import pytest

    from tests.conftest import GitSandbox

FUTURE = "from __future__ import annotations\n\n\n"


def imports_module(count: int) -> str:
    """Return a module with ``count`` internal imports (coupling target 10)."""
    lines = "".join(f"from pkg import m{n}\n" for n in range(count))
    names = ", ".join(f"m{n}" for n in range(count))
    return f"{FUTURE}{lines}\nUSED = ({names},)\n"


def branches_module(count: int) -> str:
    """Return a module of one function of complexity ``count + 1`` (target 10)."""
    tests = "".join(f"    if a == {n}:\n        return {n}\n" for n in range(count))
    return f"{FUTURE}def pick(a: int) -> int:\n{tests}    return -1\n"


SHAPES = {
    "oo": (branches_module, "max_complexity"),
    "coupling": (imports_module, "efferent_coupling"),
}


class Branch:
    """A feature branch of a repository, driven through one gate's verbs."""

    _box: GitSandbox
    _capsys: pytest.CaptureFixture[str]
    _gate: str

    def __new__(
        cls, box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
    ) -> Self:
        self = super().__new__(cls)
        self._box, self._capsys, self._gate = box, capsys, gate
        return self

    def start(self, files: dict[str, str], *, recorded: bool = True) -> None:
        """Commit ``files`` on main, with their baseline unless not ``recorded``."""
        leaves = {f"pkg/m{n}.py": FUTURE for n in range(14)}
        for path, text in {"pkg/__init__.py": FUTURE, **leaves, **files}.items():
            self._box.write(path, text)
        self._box.run_git("add", "-A")
        if recorded:
            self.accept("update")
        self._box.commit("main")
        self._box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
        self._box.run_git("checkout", "-q", "-b", "feature")

    def edit(self, path: str, text: str) -> None:
        """Write ``path`` and stage it, so the gate sees a new file as touched."""
        self._box.write(path, text)
        self._box.run_git("add", "-A")

    def run(self, verb: str, *options: str) -> tuple[int, str]:
        """Run one gate verb; return its exit code and report."""
        self._capsys.readouterr()
        code = main([self._gate, verb, "pkg", *options])
        return code, self._capsys.readouterr().out

    def accept(self, verb: str) -> None:
        """Run a gate verb that must pass."""
        code, out = self.run(verb)
        assert code == 0, out

    def row(self, path: str) -> dict[str, float]:
        """Return the in-tree row of ``path``."""
        name = f"{self._gate}-baseline.json"
        baseline = self._box.root / ".punt-labs" / "oo-ratchet" / name
        rows: dict[str, dict[str, float]] = json.loads(baseline.read_text())
        return rows[path]
