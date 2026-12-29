"""Tests for the ported vox OO ratchet (``oo_ratchet.oo``).

The suite pins three things: the pure comparison/metric logic (``Thresholds``,
``module_metrics``), the merge-base ``check`` semantics driven end-to-end through
a real git tree (the equivalence proof — known-good passes, known-bad classes of
regression fail), and the fail-closed boundaries (a corrupt base baseline blob
raises ``StateError`` rather than fail-open).
"""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as oo_main
from oo_ratchet.core.adapters.committedstate import GitCommittedState
from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.statefiles import OO_AUDIT, OO_BASELINE
from oo_ratchet.core.domain.changes import Diff
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.metrics import Metric
from oo_ratchet.oo.metrics import module_metrics
from oo_ratchet.oo.thresholds import OO_METRICS
from oo_ratchet.oo.tree import Scorer
from tests.gate_runs import Ratchet, Scored

if TYPE_CHECKING:
    from tests.conftest import GitSandbox


def _scores(source: str) -> dict[str, float | int]:
    """Parse ``source`` and score it, as the scorer does for a file."""
    return module_metrics(source, ast.parse(source))


def test_cli_main_is_callable() -> None:
    """The package resolves as ``oo_ratchet.oo`` (regular-package path)."""
    assert callable(oo_main)


# A minimal, standards-clean module with hand-derived metrics.
_WIDGET_SOURCE = '''\
"""Doc."""

from __future__ import annotations

from typing import Self


class Widget:
    """A widget."""

    _size: int

    def __new__(cls, size: int) -> Self:
        self = super().__new__(cls)
        self._size = size
        return self

    @property
    def size(self) -> int:
        return self._size
'''


class TestThresholds:
    """The direction-aware comparison semantics per operator kind."""

    def test_meets_ge(self) -> None:
        assert OO_METRICS.metric("encapsulation_ratio").meets(1.0) is True
        assert OO_METRICS.metric("encapsulation_ratio").meets(0.99) is False

    def test_meets_le(self) -> None:
        assert OO_METRICS.metric("max_complexity").meets(10) is True
        assert OO_METRICS.metric("max_complexity").meets(11) is False

    def test_meets_eq(self) -> None:
        assert OO_METRICS.metric("init_violations").meets(0) is True
        assert OO_METRICS.metric("init_violations").meets(1) is False

    def test_better_or_equal_ge(self) -> None:
        assert (
            OO_METRICS.metric("encapsulation_ratio").better_or_equal(
                Metric.Change(0.9, 0.8)
            )
            is True
        )
        assert (
            OO_METRICS.metric("encapsulation_ratio").better_or_equal(
                Metric.Change(0.7, 0.8)
            )
            is False
        )

    def test_better_or_equal_le(self) -> None:
        assert (
            OO_METRICS.metric("max_complexity").better_or_equal(
                Metric.Change(13.0, 13.0)
            )
            is True
        )
        assert (
            OO_METRICS.metric("max_complexity").better_or_equal(
                Metric.Change(13.5, 13.0)
            )
            is False
        )

    def test_module_size_is_a_ceiling(self) -> None:
        # Under 400 code lines, growth is not a regression (PL-1685);
        # over it, any growth is.
        assert (
            OO_METRICS.metric("module_size").better_or_equal(Metric.Change(101, 100))
            is True
        )
        assert (
            OO_METRICS.metric("module_size").better_or_equal(Metric.Change(451, 450))
            is False
        )

    def test_better_or_equal_eq_is_distance_to_target(self) -> None:
        # future_annotations target is 1; 1 is as good as 1, 0 is worse.
        assert (
            OO_METRICS.metric("future_annotations").better_or_equal(Metric.Change(1, 1))
            is True
        )
        assert (
            OO_METRICS.metric("future_annotations").better_or_equal(Metric.Change(0, 1))
            is False
        )

    def test_strictly_better(self) -> None:
        assert (
            OO_METRICS.metric("max_complexity").strictly_better(Metric.Change(11, 12))
            is True
        )
        assert (
            OO_METRICS.metric("max_complexity").strictly_better(Metric.Change(12, 12))
            is False
        )


class TestModuleMetrics:
    """Golden per-module metric values on a known source."""

    def _metrics(self) -> dict[str, float | int]:
        return _scores(_WIDGET_SOURCE)

    def test_structural_metrics(self) -> None:
        m = self._metrics()
        assert m["classes_per_module"] == 1
        assert m["method_ratio"] == 1.0  # 2 methods, 0 top-level functions
        assert m["class_to_func_ratio"] == 1.0
        assert m["future_annotations"] == 1
        assert m["init_violations"] == 0  # __new__, not __init__

    def test_encapsulation_metrics(self) -> None:
        m = self._metrics()
        assert m["encapsulation_ratio"] == 1.0  # self._size is private
        assert m["public_attr_violations"] == 0

    def test_param_and_complexity_metrics(self) -> None:
        m = self._metrics()
        # __new__(cls, size) -> 1 real param; size(self) -> 0. avg = 0.5.
        assert m["avg_params"] == 0.5
        assert m["max_complexity"] == 1


# --- merge-base check: real git tree, scored against the base-commit blob ---

_CALC_HEAD = '''\
"""Calc."""

from __future__ import annotations

from typing import Self


class Calc:
    """A calculator."""

    _value: int

    def __new__(cls, value: int) -> Self:
        self = super().__new__(cls)
        self._value = value
        return self

    def classify(self, n: int) -> str:
'''


def _calc(branches: int) -> str:
    """Return the Calc module whose ``classify`` has complexity ``branches + 1``."""
    ifs = "".join(
        f'        if n > {i}:\n            return "over {i}"\n' for i in range(branches)
    )
    return f'{_CALC_HEAD}{ifs}        return "neg"\n'


# classify has complexity 12: over the limit of 10, where max_complexity is
# compared value by value. At or under the limit a move is neither a regression
# nor an improvement.
_BASE_SOURCE = _calc(11)

# Extract-method style win: classify loses its branches, max_complexity drops.
_GOOD_SOURCE = '''\
"""Calc."""

from __future__ import annotations

from typing import Self


class Calc:
    """A calculator."""

    _value: int

    def __new__(cls, value: int) -> Self:
        self = super().__new__(cls)
        self._value = value
        return self

    def classify(self, n: int) -> str:
        return "unknown"
'''

# max_complexity regresses (12 -> 14) via added branches.
_BAD_COMPLEXITY_SOURCE = _calc(13)

# public_attr_violations 0 -> 1, encapsulation_ratio 1.0 -> 0.0.
_BAD_PUBLIC_ATTR_SOURCE = _BASE_SOURCE.replace("self._value", "self.value")

# Grows the module past the 400-code-line ceiling: a module_size regression.
_BAD_MODULE_SIZE_SOURCE = (
    _BASE_SOURCE + "\n\n" + "".join(f"V{i} = {i}\n" for i in range(400))
)


def _seat(argv: list[str]) -> int:
    """Score with a writer verb, tolerating the CI write guard."""
    return oo_main([*argv, "--allow-ci-write"])


def _check(base: str) -> int:
    """Run oo check against a resolved base ref, fail-closed."""
    argv = ["oo", "check", "src", "--base-ref", base, "--require-base"]
    return oo_main(argv)


def _check_against_base(
    sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    base_src: str,
    head_src: str,
) -> int:
    """Seat base=base_src, move to head_src, and run --check against the base."""
    monkeypatch.chdir(sandbox.root)
    sandbox.write("src/mod.py", base_src)
    assert _seat(["oo", "rebaseline", "src", "--reason", "seed"]) == 0
    base = sandbox.commit("base")
    sandbox.write("src/mod.py", head_src)
    # Reseat the in-tree lock to the head scores; the comparison floor stays the
    # base-commit blob, so a laundered in-tree edit cannot lower it.
    assert _seat(["oo", "rebaseline", "src", "--reason", "seed"]) == 0
    return _check(base)


class TestMergeBaseCheck:
    """--check compares HEAD metrics against the base-commit baseline blob."""

    def test_known_good_diff_passes(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = _check_against_base(git_sandbox, monkeypatch, _BASE_SOURCE, _GOOD_SOURCE)
        out = capsys.readouterr().out
        assert code == 0
        # Proves the base blob (not the reseated in-tree lock) was the floor:
        # against the in-tree lock the diff is a no-op and nothing would improve.
        assert "at least one metric improved" in out

    def test_bad_complexity_regression_fails(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = _check_against_base(
            git_sandbox, monkeypatch, _BASE_SOURCE, _BAD_COMPLEXITY_SOURCE
        )
        out = capsys.readouterr().out
        assert code == 1
        assert "regression detected" in out
        assert "max_complexity" in out

    def test_bad_public_attr_regression_fails(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = _check_against_base(
            git_sandbox, monkeypatch, _BASE_SOURCE, _BAD_PUBLIC_ATTR_SOURCE
        )
        out = capsys.readouterr().out
        assert code == 1
        assert "regression detected" in out
        assert "public_attr_violations" in out or "encapsulation_ratio" in out

    def test_bad_module_size_regression_fails(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = _check_against_base(
            git_sandbox, monkeypatch, _BASE_SOURCE, _BAD_MODULE_SIZE_SOURCE
        )
        out = capsys.readouterr().out
        assert code == 1
        assert "regression detected" in out
        assert "module_size" in out

    def test_require_base_unresolvable_fails_closed(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        git_sandbox.write("src/mod.py", _BASE_SOURCE)
        assert _seat(["oo", "rebaseline", "src", "--reason", "seed"]) == 0
        git_sandbox.commit("base")
        code = oo_main(
            ["oo", "check", "src", "--base-ref", "nonexistent", "--require-base"]
        )
        assert code == 1
        assert "unresolvable" in capsys.readouterr().out


class TestAuditCompleteness:
    """--audit-completeness: every scored file must be in the in-tree baseline."""

    def test_missing_entry_fails(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        git_sandbox.write("src/mod.py", _WIDGET_SOURCE)
        git_sandbox.write(".punt-labs/oo-ratchet/oo-baseline.json", "{}\n")
        code = oo_main(["oo", "audit", "src"])
        assert code == 1
        assert "missing from baseline" in capsys.readouterr().out

    def test_complete_baseline_passes(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        git_sandbox.write("src/mod.py", _WIDGET_SOURCE)
        assert _seat(["oo", "rebaseline", "src", "--reason", "seed"]) == 0
        assert oo_main(["oo", "audit", "src"]) == 0


class TestFailClosedOnCorruptBlob:
    """A corrupt base baseline blob raises StateError — never fail-open."""

    def _commit_baseline(self, sandbox: GitSandbox, blob: str) -> str:
        sandbox.write("src/mod.py", _WIDGET_SOURCE)
        sandbox.write(".punt-labs/oo-ratchet/oo-baseline.json", blob)
        return sandbox.commit("corrupt baseline")

    def test_non_dict_entry_raises(self, git_sandbox: GitSandbox) -> None:
        sha = self._commit_baseline(git_sandbox, '{"src/mod.py": "not-a-dict"}\n')
        committed = GitCommittedState(GitRepo(git_sandbox.root), OO_BASELINE, OO_AUDIT)
        with pytest.raises(StateError, match="non-dict entry"):
            committed.baseline_at(sha)

    def test_non_numeric_metric_raises(self, git_sandbox: GitSandbox) -> None:
        sha = self._commit_baseline(
            git_sandbox, '{"src/mod.py": {"module_size": "big"}}\n'
        )
        committed = GitCommittedState(GitRepo(git_sandbox.root), OO_BASELINE, OO_AUDIT)
        with pytest.raises(StateError, match="non-numeric metric"):
            committed.baseline_at(sha)

    def test_bool_metric_raises(self, git_sandbox: GitSandbox) -> None:
        # A bool is an int subclass that would compare as 0/1 (fail-open).
        sha = self._commit_baseline(
            git_sandbox, '{"src/mod.py": {"future_annotations": true}}\n'
        )
        committed = GitCommittedState(GitRepo(git_sandbox.root), OO_BASELINE, OO_AUDIT)
        with pytest.raises(StateError, match="non-numeric metric"):
            committed.baseline_at(sha)

    def test_check_reports_nonzero_not_fail_open(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        sha = self._commit_baseline(git_sandbox, '{"src/mod.py": "not-a-dict"}\n')
        code = oo_main(["oo", "check", "src", "--base-ref", sha, "--require-base"])
        assert code == 1
        assert "FAIL" in capsys.readouterr().out


class TestScorerRepoRelativeKeys:
    """Baseline keys are repo-relative POSIX regardless of the CLI path spelling."""

    def test_keys_are_repo_relative(
        self, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        git_sandbox.write("src/pkg/mod.py", _WIDGET_SOURCE)
        scorer = Scorer(git_sandbox.root / "src", git_sandbox.root)
        assert "src/pkg/mod.py" in scorer.files

    def test_ratchet_check_trivial_when_no_python_touched(
        self, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        git_sandbox.write("src/mod.py", _WIDGET_SOURCE)
        assert _seat(["oo", "rebaseline", "src", "--reason", "seed"]) == 0
        base = git_sandbox.commit("base")
        git_sandbox.write("README.md", "# docs only\n")
        ratchet = Ratchet(git_sandbox.root)
        outcome = ratchet.check(
            Scored(git_sandbox.root / "src", git_sandbox.root),
            base_ref=base,
            require_base=True,
        )
        assert outcome.exit_code == 0
        assert "No Python files touched" in outcome.lines[0]


class TestDiffFromNameStatus:
    """Unit coverage for ``Diff.from_name_status`` against synthetic output."""

    def test_parses_modified_and_added_files(self) -> None:
        out = "M\tsrc/mod.py\nA\tsrc/new.py\n"
        result = Diff.from_name_status(out)
        assert result.touched == frozenset({"src/mod.py", "src/new.py"})
        assert result.renames == {}

    def test_parses_rename_with_provenance(self) -> None:
        out = "R100\tsrc/old.py\tsrc/new.py\n"
        result = Diff.from_name_status(out)
        assert result.touched == frozenset({"src/new.py"})
        assert result.renames == {"src/new.py": "src/old.py"}

    def test_blank_lines_are_skipped(self) -> None:
        out = "M\tsrc/mod.py\n\n"
        result = Diff.from_name_status(out)
        assert result.touched == frozenset({"src/mod.py"})
