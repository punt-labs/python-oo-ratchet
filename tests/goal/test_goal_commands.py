"""The commands ``goal show`` prints select exactly what it scanned, and never wrap."""

from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.adapters.goalfixes import FixList, FixRequest
from oo_ratchet.core.application.goalplanner import DefaultPlanner
from oo_ratchet.core.domain.distance import Distance, Standing
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.goalspec import Target
from oo_ratchet.core.domain.mode import Mode
from oo_ratchet.core.domain.remedies import Remedies
from oo_ratchet.core.domain.standings import Standings
from oo_ratchet.sources import Sources
from tests.layers_repo import PYPROJECT, LayersRepo

if TYPE_CHECKING:
    from collections.abc import Iterable

GOAL = "[tool.oo-ratchet.goal.design-advisory]\nallow = 0\n"
BAG = (
    "class Bag:\n    def a(self) -> int:\n        return 1\n\n"
    "    def b(self) -> int:\n        return 2\n"
)
UNKNOWN_RING = "layers:edge:kernal:app.service"


def commands_in(text: str) -> list[list[str]]:
    """Return the argv, minus ``oo-ratchet``, of each backticked command."""
    return [shlex.split(c)[1:] for c in re.findall(r"`(oo-ratchet [^`]+)`", text)]


def files_of(argv: list[str]) -> list[Path]:
    """Return the files a printed ``<gate> <verb> SRC... [--namespace NS]`` scans."""
    roots = [a for a in argv[2:] if not a.startswith("--") and a != "app"]
    namespace = "app" if "--namespace" in argv else None
    return Sources.files(Sources.select(roots, namespace))


@pytest.fixture
def two_roots(repo: LayersRepo) -> tuple[Path, Path]:
    """Return two portions of the ``app`` namespace, the second holding a finding."""
    repo.write("src2/app/extra.py", BAG)
    repo.write("pyproject.toml", PYPROJECT + "\n" + GOAL)
    return repo.root / "src" / "app", repo.root / "src2" / "app"


class TestSelection:
    def test_printed_commands_scan_the_same_files_for_a_namespace_selection(
        self, two_roots: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
    ) -> None:
        first, second = two_roots
        used = ["goal", "show", str(first), str(second), "--namespace", "app"]
        assert dispatch([*used, "--all"]) == 0
        printed = commands_in(capsys.readouterr().out)
        assert printed
        want = Sources.files(Sources.select([str(first), str(second)], "app"))
        for argv in printed:
            assert argv[:2] == ["design", "list"]
            assert files_of(argv) == want
            assert dispatch(argv) in (0, 1)
            capsys.readouterr()


class TestHint:
    def test_the_undeclared_layer_hint_runs_without_configured_roots(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo.write("pyproject.toml", PYPROJECT + "\n[tool.oo-ratchet.goal.layers]\n")
        src = repo.root / "src" / "app"
        capsys.readouterr()
        assert dispatch(["goal", "show", str(src), "--cause", UNKNOWN_RING]) == 2
        hints = commands_in(capsys.readouterr().err)
        assert [h[:2] for h in hints] == [["goal", "show"]]
        assert dispatch(hints[0]) in (0, 1)


def fix_text(source: Iterable[Path]) -> str:
    """Return the printed fix list for one generic-advice cause over ``source``."""
    gap = Gap("oo", "mystery-rule", "src/a.py", "", 2, "")
    standing = Standing("oo", Target(Mode.ENFORCE, 0), Distance((gap,)))
    args = FixRequest.arguments(tuple(source), None)
    steps = DefaultPlanner(Remedies(source=args)).steps(Standings((standing,)))
    return "\n".join(FixList(steps, None, 5).lines())


class TestWrapping:
    @pytest.mark.parametrize(
        "path",
        [
            Path("/work/a dir with spaces/pkg"),
            Path("/work/" + "very-long-directory-name-" * 6 + "/pkg"),
        ],
    )
    def test_a_command_is_never_broken_across_lines(self, path: Path) -> None:
        command = f"oo-ratchet oo show {shlex.quote(str(path))}"
        assert f"`{command}`" in fix_text([path])

    def test_namespace_selection_is_in_the_arguments(self) -> None:
        args = FixRequest.arguments((Path("/a/app"), Path("/b/app")), "app")
        assert shlex.split(args) == ["/a/app", "/b/app", "--namespace", "app"]
