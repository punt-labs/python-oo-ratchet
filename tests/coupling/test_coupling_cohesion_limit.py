"""A cohesion score is a limit: it may move up to its target, never past it.

Comparing ``max_lcom`` and ``avg_lcom`` value by value paid for splitting a
class that already met its target, and refused a cohesive class one more
method. Both are ranked as ceilings, like ``efferent_coupling``, and both
have the class limit as their target: the average of a file is never above
its worst class, so it fails nothing the class limit passes.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as oo_ratchet_main
from oo_ratchet.core.adapters.jsonstore import JsonBaselineStore
from oo_ratchet.core.domain.metrics import Metric
from oo_ratchet.coupling.thresholds import COUPLING_METRICS

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

BASELINE = ".punt-labs/oo-ratchet/coupling-baseline.json"
AUDIT = ".punt-labs/oo-ratchet/coupling-audit.jsonl"

# (methods sharing one field, methods each on a field of their own) -> LCOM.
COHESIVE = (2, 0)  # 0.0
LOW = (4, 1)  # 0.4
MID = (3, 1)  # 0.5
HIGH = (3, 2)  # 0.7
OVER = (2, 2)  # 0.833
SPLIT = (0, 2)  # 1.0


class Shape:
    """A module whose one class under test has a chosen cohesion score.

    ``fillers`` cohesive classes ride along: they pull the module's average
    down, so the worst class can be moved while the average stays under its
    own target.
    """

    _sandbox: GitSandbox
    _fillers: int
    path: str = "src/pkg/shape.py"

    def __new__(cls, sandbox: GitSandbox, fillers: int = 0) -> Shape:
        self = super().__new__(cls)
        self._sandbox = sandbox
        self._fillers = fillers
        return self

    @staticmethod
    def _klass(name: str, shared: int, lone: int) -> str:
        together = [
            f"    def s{n}(self) -> int:\n        return self._a\n"
            for n in range(shared)
        ]
        apart = [
            f"    def l{n}(self) -> int:\n        return self._f{n}\n"
            for n in range(lone)
        ]
        return f"class {name}:\n" + "\n".join(together + apart)

    def shaped(self, shared: int, lone: int) -> None:
        """Give the class ``shared`` methods on one field and ``lone`` apart."""
        classes = [self._klass("Subject", shared, lone)]
        classes += [self._klass(f"Filler{n}", *COHESIVE) for n in range(self._fillers)]
        header = "from __future__ import annotations\n\n\n"
        self._sandbox.write(self.path, header + "\n\n".join(classes))

    def seat(self, shared: int, lone: int) -> str:
        """Commit the package with its baseline and return the commit."""
        self.shaped(shared, lone)
        argv = ["coupling", "rebaseline", "src/pkg", "--reason", "seat"]
        assert oo_ratchet_main([*argv, "--allow-ci-write"]) == 0
        return self._sandbox.commit("base")

    def check(self, base: str) -> int:
        """Run ``check`` against ``base``."""
        return oo_ratchet_main(
            ["coupling", "check", "src/pkg", "--base-ref", base, "--require-base"]
        )

    def update(self, base: str) -> int:
        """Run ``update`` against ``base``."""
        return oo_ratchet_main(
            ["coupling", "update", "src/pkg", "--base-ref", base, "--allow-ci-write"]
        )

    def bless(self, base: str) -> dict[str, object]:
        """Bless the module against ``base`` and return the audit line."""
        argv = ["coupling", "rebaseline", "src/pkg", "--file", self.path]
        argv += ["--reason", "r", "--base-ref", base, "--allow-ci-write"]
        assert oo_ratchet_main(argv) == 0
        lines = (self._sandbox.root / AUDIT).read_text().splitlines()
        line: dict[str, object] = json.loads(lines[-1])
        return line

    def recorded(self, metric: str) -> float:
        """Return ``metric`` in the module's baseline row."""
        rows = JsonBaselineStore(self._sandbox.root / BASELINE).rows()
        return rows[self.path][metric]


@pytest.fixture
def shape(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Shape:
    monkeypatch.chdir(git_sandbox.root)
    return Shape(git_sandbox)


@pytest.fixture
def diluted(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Shape:
    """Three cohesive classes keep the average at a quarter of the worst."""
    monkeypatch.chdir(git_sandbox.root)
    return Shape(git_sandbox, fillers=3)


class TestTheFixtureScoresWhatItSays:
    @pytest.mark.parametrize(
        ("shape_of", "score"),
        [(COHESIVE, 0.0), (LOW, 0.4), (MID, 0.5), (HIGH, 0.7), (OVER, 0.833)],
    )
    def test_one_class_scores_the_same_worst_and_average(
        self, shape: Shape, shape_of: tuple[int, int], score: float
    ) -> None:
        shape.seat(*shape_of)
        assert shape.recorded("max_lcom") == score
        assert shape.recorded("avg_lcom") == score

    def test_fillers_leave_the_worst_and_quarter_the_average(
        self, diluted: Shape
    ) -> None:
        diluted.seat(*SPLIT)
        assert diluted.recorded("max_lcom") == 1.0
        assert diluted.recorded("avg_lcom") == 0.25


class TestRiseWithinTheTarget:
    @pytest.mark.parametrize(
        ("before", "after"), [(COHESIVE, LOW), (LOW, MID), (LOW, HIGH)]
    )
    def test_both_scores_may_rise_to_the_class_target(
        self,
        shape: Shape,
        git_sandbox: GitSandbox,
        before: tuple[int, int],
        after: tuple[int, int],
    ) -> None:
        base = shape.seat(*before)
        shape.shaped(*after)
        assert shape.check(base) == 0
        assert shape.update(base) == 0
        audit = (git_sandbox.root / AUDIT).read_text().splitlines()
        assert '"verdict":"pass"' in audit[-1]
        assert '"files_improved":0' in audit[-1]

    def test_the_worst_class_may_rise_to_its_own_target(self, diluted: Shape) -> None:
        base = diluted.seat(*COHESIVE)
        diluted.shaped(*HIGH)
        assert diluted.check(base) == 0
        assert diluted.update(base) == 0
        assert diluted.recorded("max_lcom") == 0.7


class TestFallWithinTheTargetEarnsNothing:
    def test_a_bless_files_it_under_within_limit_not_deltas(self, shape: Shape) -> None:
        base = shape.seat(*LOW)
        shape.shaped(*COHESIVE)
        audit = shape.bless(base)
        assert audit["deltas"] == {}
        moved = {"max_lcom": [0.4, 0.0], "avg_lcom": [0.4, 0.0]}
        assert audit["within_limit"] == {shape.path: moved}

    def test_an_update_counts_no_improved_file(
        self, shape: Shape, git_sandbox: GitSandbox, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base = shape.seat(*LOW)
        shape.shaped(*COHESIVE)
        capsys.readouterr()
        assert shape.update(base) == 0
        assert "files improved: 0" in capsys.readouterr().out
        audit = (git_sandbox.root / AUDIT).read_text().splitlines()
        assert '"files_improved":0' in audit[-1]
        assert shape.recorded("max_lcom") == 0.0

    @pytest.mark.parametrize("name", ["max_lcom", "avg_lcom"])
    @pytest.mark.parametrize(("base", "current"), [(0.4, 0.0), (0.0, 0.4)])
    def test_the_gate_table_ranks_it_level(
        self, name: str, base: float, current: float
    ) -> None:
        metric = COUPLING_METRICS.metric(name)
        reading = Metric.Reading(current, base)
        assert metric.classify(reading, waived=False) == "PASS"


class TestRiseAcrossTheTarget:
    def test_a_lone_class_crossing_the_class_target_fails_both(
        self, shape: Shape, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base = shape.seat(*LOW)
        shape.shaped(*OVER)
        capsys.readouterr()
        assert shape.check(base) == 1
        refused = capsys.readouterr().out.split("FAIL:")[1]
        assert "avg_lcom" in refused
        assert "max_lcom" in refused
        assert shape.update(base) == 1
        assert shape.recorded("avg_lcom") == 0.4

    def test_the_worst_class_crossing_its_target_fails(
        self, diluted: Shape, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base = diluted.seat(*HIGH)
        diluted.shaped(*OVER)
        capsys.readouterr()
        assert diluted.check(base) == 1
        refused = capsys.readouterr().out.split("FAIL:")[1]
        assert "max_lcom" in refused
        assert "avg_lcom" not in refused
        assert diluted.update(base) == 1
        assert diluted.recorded("max_lcom") == 0.7


class TestMovesAboveTheTarget:
    def test_a_rise_fails(self, diluted: Shape) -> None:
        base = diluted.seat(*OVER)
        diluted.shaped(*SPLIT)
        assert diluted.check(base) == 1
        assert diluted.update(base) == 1

    def test_a_fall_that_stays_over_passes_as_an_improvement(
        self, diluted: Shape, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base = diluted.seat(*SPLIT)
        diluted.shaped(*OVER)
        capsys.readouterr()
        assert diluted.check(base) == 0
        rows = capsys.readouterr().out.splitlines()
        worst = next(row for row in rows if "max_lcom" in row)
        assert worst.endswith("IMPROVED")
        assert diluted.update(base) == 0
        assert "files improved: 1" in capsys.readouterr().out


def _cap(sandbox: GitSandbox, path: str, row: str) -> None:
    table = f'[tool.oo-ratchet.coupling.caps]\n"{path}" = '
    sandbox.write("pyproject.toml", f"{table}{{ {row} }}\n")


class TestTheLimitOfEachFile:
    def test_a_cap_on_the_base_is_the_limit(
        self, diluted: Shape, git_sandbox: GitSandbox
    ) -> None:
        _cap(git_sandbox, diluted.path, "max_lcom = 0.9")
        base = diluted.seat(*HIGH)
        diluted.shaped(*OVER)
        assert diluted.check(base) == 0
        diluted.shaped(*SPLIT)
        assert diluted.check(base) == 1

    def test_a_cap_raised_in_the_change_cannot_be_used_unaudited(
        self, diluted: Shape, git_sandbox: GitSandbox
    ) -> None:
        base = diluted.seat(*HIGH)
        _cap(git_sandbox, diluted.path, "max_lcom = 1.0")
        diluted.shaped(*SPLIT)
        assert diluted.check(base) == 1
        assert diluted.update(base) == 1
        assert diluted.recorded("max_lcom") == 0.7

    def test_a_tight_cap_the_change_deletes_still_binds(
        self, diluted: Shape, git_sandbox: GitSandbox
    ) -> None:
        _cap(git_sandbox, diluted.path, "max_lcom = 0.5")
        base = diluted.seat(*LOW)
        git_sandbox.write("pyproject.toml", "")
        diluted.shaped(*HIGH)
        assert diluted.check(base) == 1
        assert diluted.update(base) == 1

    def test_an_unreadable_base_table_lets_no_score_rise(
        self, shape: Shape, git_sandbox: GitSandbox
    ) -> None:
        shape.seat(*COHESIVE)
        git_sandbox.write("pyproject.toml", "[tool.oo-ratchet.coupling]\nbad = 1\n")
        base = git_sandbox.commit("broken table")
        git_sandbox.write("pyproject.toml", "")
        assert shape.check(base) == 0
        shape.shaped(*LOW)
        assert shape.check(base) == 1
