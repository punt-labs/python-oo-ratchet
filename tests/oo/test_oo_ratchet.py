"""Integration tests for the merge-base ratchet against real tmp git repos.

Covers the load-bearing behaviors: merge-base base-compare (incl. the
concurrent-main-advance case), scoped update never loosening, the relax
waiver, rename carry, completeness enumeration, the CI-write guard, and the
bootstrap fallback.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Self

import pytest

import oo_ratchet.oo.cli as cli_module
from oo_ratchet.__main__ import main
from oo_ratchet.core.adapters.committedstate import GitCommittedState
from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.statefiles import OO_AUDIT, OO_BASELINE
from oo_ratchet.core.domain.errors import GitError, IncompleteScanError, StateError
from tests.gate_runs import Ratchet, Scored, Writer
from tests.programs import program
from tests.state_files import write_state

# Every test drives a real ``git init``/``commit``/``checkout`` sequence plus a
# real ``tools/oo_ratchet`` subprocess invocation per assertion -- genuinely
# slow relative to the mocked-boundary suite (measured: this file plus its
# three siblings, 153 tests, took 32s wall on a clean, uncontended run; see
# TESTING.md, which also records the ~8x slowdown observed under CPU
# contention from other agents sharing the dev box).
pytestmark = pytest.mark.slow

GOOD = '''from __future__ import annotations


class Widget:
    """A widget."""

    _n: int

    def __new__(cls, n: int) -> "Widget":
        self = super().__new__(cls)
        self._n = n
        return self

    def label(self) -> str:
        return "pos"
'''

WORSE = '''from __future__ import annotations


class Widget:
    """A widget."""

    _n: int

    def __new__(cls, n: int) -> "Widget":
        self = super().__new__(cls)
        self._n = n
        return self

    def label(self) -> str:
        if self._n > 0:
            return "over 0"
        if self._n > 1:
            return "over 1"
        if self._n > 2:
            return "over 2"
        if self._n > 3:
            return "over 3"
        if self._n > 4:
            return "over 4"
        if self._n > 5:
            return "over 5"
        if self._n > 6:
            return "over 6"
        if self._n > 7:
            return "over 7"
        if self._n > 8:
            return "over 8"
        if self._n > 9:
            return "over 9"
        if self._n > 10:
            return "over 10"
        return "neg"

    def size(self) -> int:
        return self._n
'''
# WORSE is over the limit on max_complexity (12 against 10), where a rise is a
# regression; under the limit a rise is not. A function of complexity 12
# holds 7 above 5, so complexity_excess (7 against 5) is off target with it.

# One branch short of WORSE: max_complexity 11, also over the limit. A rename
# from it to WORSE is a regression (11 -> 12) on a file git still pairs with
# its old path; GOOD and WORSE differ too much for git to call it a rename.
_LAST_BRANCH = '        if self._n > 10:\n            return "over 10"\n'
assert _LAST_BRANCH in WORSE, "WORSE fixture drifted; NEARLY_WORSE target missing"
NEARLY_WORSE = WORSE.replace(_LAST_BRANCH, "")

# GOOD with two nested branches in label(): max_complexity 3, inside the limit
# of 10 like every other number, so against GOOD nothing is worse or better.
MODEST = GOOD.replace(
    '        return "pos"\n',
    "        if self._n > 0:\n"
    "            if self._n > 10:\n"
    '                return "big"\n'
    '            return "pos"\n'
    '        return "neg"\n',
)
assert MODEST != GOOD, "GOOD fixture drifted; MODEST target missing"

BROKEN = "def oops(:\n    pass\n"

# Byte-different from GOOD but metric-identical: same line count, same
# complexity, only a string literal differs. Models a mechanical version bump
# (e.g. __version__ = "1.0.0" -> "1.0.1") that touches a scored file yet
# improves no metric. Guard the substring so a drift in GOOD fails loudly here
# instead of silently no-op'ing .replace() (GOOD_VARIANT == GOOD would stop
# exercising the metric-neutral case).
assert 'return "pos"' in GOOD, "GOOD fixture drifted; GOOD_VARIANT target missing"
GOOD_VARIANT = GOOD.replace('return "pos"', 'return "neg"')
# Off target on future_annotations: no metric can be at target, so a neutral
# change must still improve something.
OFF_TARGET = GOOD.replace("from __future__ import annotations\n", "")
OFF_TARGET_VARIANT = OFF_TARGET.replace('return "pos"', 'return "neg"')
assert OFF_TARGET != GOOD and OFF_TARGET_VARIANT != OFF_TARGET


class GitFixture:
    """A throwaway git repo for exercising the ratchet end to end."""

    _root: Path

    def __new__(cls, tmp: Path) -> Self:
        self = super().__new__(cls)
        subprocess.run(
            [program("git"), "init", "-q", "-b", "main"], cwd=tmp, check=True
        )
        for key, val in (
            ("user.email", "t@example.com"),
            ("user.name", "Tester"),
            ("commit.gpgsign", "false"),
            # git 2.47+ runs auto-maintenance detached after a commit; it writes
            # .git/objects/maintenance.lock while a test copies the repository.
            ("maintenance.auto", "false"),
            ("gc.auto", "0"),
        ):
            subprocess.run([program("git"), "config", key, val], cwd=tmp, check=True)
        out = subprocess.run(
            [program("git"), "rev-parse", "--show-toplevel"],
            cwd=tmp,
            check=True,
            capture_output=True,
            text=True,
        )
        self._root = Path(out.stdout.strip())
        return self

    @property
    def root(self) -> Path:
        """Return the repository root."""
        return self._root

    def write(self, rel: str, content: str) -> None:
        path = self._root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def write_baseline(self, data: dict[str, dict[str, float]]) -> None:
        write_state(
            self._root / ".punt-labs/oo-ratchet/oo-baseline.json",
            json.dumps(data, indent=2) + "\n",
        )

    def snapshot(self, subdir: str) -> None:
        scorer = self.scorer(subdir)
        self.write_baseline(scorer.rows)

    def commit(self, msg: str) -> str:
        subprocess.run([program("git"), "add", "-A"], cwd=self._root, check=True)
        subprocess.run(
            [program("git"), "commit", "-q", "-m", msg], cwd=self._root, check=True
        )
        return self._head()

    def move(self, src: str, dst: str) -> None:
        (self._root / dst).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([program("git"), "mv", src, dst], cwd=self._root, check=True)

    def checkout_new(self, branch: str) -> None:
        subprocess.run(
            [program("git"), "checkout", "-q", "-b", branch], cwd=self._root, check=True
        )

    def checkout(self, branch: str) -> None:
        subprocess.run(
            [program("git"), "checkout", "-q", branch], cwd=self._root, check=True
        )

    def set_origin_main(self, sha: str) -> None:
        subprocess.run(
            [program("git"), "update-ref", "refs/remotes/origin/main", sha],
            cwd=self._root,
            check=True,
        )

    def _head(self) -> str:
        out = subprocess.run(
            [program("git"), "rev-parse", "HEAD"],
            cwd=self._root,
            check=True,
            capture_output=True,
            text=True,
        )
        return out.stdout.strip()

    def ratchet(self) -> Ratchet:
        return Ratchet(self._root)

    def writer(self) -> Writer:
        return Writer(self._root)

    def git(self) -> GitRepo:
        return GitRepo(self._root)

    def committed(self) -> GitCommittedState:
        return GitCommittedState(self.git(), OO_BASELINE, OO_AUDIT)

    def scorer(self, subdir: str = "sub") -> Scored:
        return Scored(self._root / subdir, self._root)


class Stored:
    """The in-tree baseline file, read as the gate wrote it."""

    _entries: dict[str, dict[str, float]]

    def __new__(cls, root: Path) -> Self:
        self = super().__new__(cls)
        path = root / ".punt-labs/oo-ratchet/oo-baseline.json"
        self._entries = json.loads(path.read_text()) if path.exists() else {}
        return self

    @property
    def entries(self) -> dict[str, dict[str, float]]:
        return self._entries

    def get(self, path: str) -> dict[str, float] | None:
        return self._entries.get(path)


@pytest.fixture
def fx(tmp_path: Path) -> GitFixture:
    return GitFixture(tmp_path)


class TestBaseCompare:
    """Compare HEAD against the baseline committed at the base commit."""

    def test_improvement_passes(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", WORSE)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("improve")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 0

    def test_regression_fails(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", WORSE)
        fx.snapshot("sub")
        fx.commit("regress")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 1
        assert any("regression" in line for line in outcome.lines)

    def test_merge_base_scopes_out_concurrent_main_change(self, fx: GitFixture) -> None:
        # gvr R1: a file regressed only on main is not in the PR's touched set.
        fx.write("sub/a.py", WORSE)
        fx.write("sub/b.py", GOOD)
        fx.snapshot("sub")
        fx.commit("fork")
        fx.checkout_new("feature")
        fx.write("sub/a.py", GOOD)  # PR improves a.py only
        fx.snapshot("sub")
        fx.commit("improve a")
        fx.checkout("main")
        fx.write("sub/b.py", WORSE)  # main regresses b.py concurrently
        fx.snapshot("sub")
        main_head = fx.commit("regress b on main")
        fx.set_origin_main(main_head)
        fx.checkout("feature")
        # Default base resolution uses merge-base(origin/main, HEAD) == fork.
        outcome = fx.ratchet().check(fx.scorer(), base_ref=None, require_base=True)
        assert outcome.exit_code == 0
        assert fx.root  # b.py's main-only regression did not fail the PR


class TestAllowNoImprovement:
    """--allow-no-improvement waives only the must-improve gate.

    Regressions, baseline lock-in, and completeness stay enforced. This is the
    gate mechanical version-bump PRs (release/* and post-release/*) need: they
    touch a scored file (__version__) but improve no metric.
    """

    def test_flag_passes_no_improvement_no_regression(self, fx: GitFixture) -> None:
        # A metric-neutral change (version bump) touches the file but neither
        # improves nor regresses: the flag lets it pass.
        fx.write("sub/w.py", OFF_TARGET)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", OFF_TARGET_VARIANT)
        fx.snapshot("sub")  # in-tree baseline == current, locked
        fx.commit("metric-neutral change")
        outcome = fx.ratchet().check(
            fx.scorer(), base_ref=base, require_base=True, allow_no_improvement=True
        )
        assert outcome.exit_code == 0
        assert any("must-improve gate waived" in line for line in outcome.lines)

    def test_flag_still_fails_regression(self, fx: GitFixture) -> None:
        # The flag never launders a regression.
        fx.write("sub/w.py", OFF_TARGET)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", WORSE)
        fx.snapshot("sub")
        fx.commit("regress")
        outcome = fx.ratchet().check(
            fx.scorer(), base_ref=base, require_base=True, allow_no_improvement=True
        )
        assert outcome.exit_code == 1
        assert any("regression" in line for line in outcome.lines)

    def test_default_still_fails_no_improvement(self, fx: GitFixture) -> None:
        # Without the flag, a metric-neutral change fails the must-improve gate
        # exactly as before -- the default is unchanged.
        fx.write("sub/w.py", OFF_TARGET)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", OFF_TARGET_VARIANT)
        fx.snapshot("sub")
        fx.commit("metric-neutral change")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 1
        assert any("no metric improved" in line for line in outcome.lines)

    def test_flag_still_enforces_lock_in(self, fx: GitFixture) -> None:
        # A stale in-tree baseline (out of date vs current) still fails under the
        # flag: lock-in is orthogonal to the must-improve gate.
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", GOOD_VARIANT)
        current = fx.scorer().rows["sub/w.py"]
        fx.write_baseline(
            {"sub/w.py": {**current, "module_size": current["module_size"] + 5}}
        )
        fx.commit("touch but leave baseline stale")
        outcome = fx.ratchet().check(
            fx.scorer(), base_ref=base, require_base=True, allow_no_improvement=True
        )
        assert outcome.exit_code == 1
        assert any("baseline out of date" in line for line in outcome.lines)

    def test_flag_still_requires_baseline_entry(self, fx: GitFixture) -> None:
        # A touched file absent from the in-tree baseline still fails under the
        # flag: completeness is orthogonal to the must-improve gate.
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", GOOD_VARIANT)
        fx.write_baseline({})  # drop the file's in-tree entry
        fx.commit("touch but empty in-tree baseline")
        outcome = fx.ratchet().check(
            fx.scorer(), base_ref=base, require_base=True, allow_no_improvement=True
        )
        assert outcome.exit_code == 1
        assert any("not in baseline" in line for line in outcome.lines)


class TestEmptyBaseBaseline:
    """An empty ``{}`` base baseline is fail-closed under --require-base."""

    def test_empty_base_baseline_fails_closed(self, fx: GitFixture) -> None:
        # An empty {} baseline at the base (truncated write / bad merge) makes
        # every touched file look new -> would pass the must-improve comparison.
        # Under require_base, fail closed exactly like a missing baseline.
        fx.write("sub/w.py", GOOD)
        fx.write_baseline({})
        base = fx.commit("base with empty baseline")
        fx.write("sub/w.py", WORSE)
        fx.commit("regress")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 1
        assert any("empty" in line for line in outcome.lines)

    def test_empty_base_baseline_local_still_parses(self, fx: GitFixture) -> None:
        # Empty {} base baseline without --require-base flows through the
        # comparison, which still runs the touched-file parse check: an
        # unparseable touched file fails loud, matching the coupling ratchet.
        fx.write("sub/w.py", GOOD)
        fx.write_baseline({})
        base = fx.commit("base with empty baseline")
        fx.write("sub/w.py", BROKEN)  # unparseable, touched
        fx.commit("break")
        with pytest.raises(IncompleteScanError, match=r"sub/w\.py could not be parsed"):
            fx.ratchet().check(fx.scorer(), base_ref=base, require_base=False)


class TestScopedUpdate:
    """Scoped update writes improvements but never loosens."""

    def test_update_refuses_regression(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", WORSE)  # regressed vs in-tree baseline
        outcome = fx.writer().update(
            fx.scorer(),
            base_ref=base,
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 1
        # baseline still holds the good (unloosened) value
        entry = Stored(fx.root).get("sub/w.py")
        assert entry is not None
        assert entry["max_complexity"] == 1.0

    def test_update_writes_improvement(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", WORSE)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", GOOD)
        outcome = fx.writer().update(
            fx.scorer(),
            base_ref=base,
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 0
        entry = Stored(fx.root).get("sub/w.py")
        assert entry is not None
        assert entry["max_complexity"] == 1.0

    def test_update_refuses_broken_touched_file_keeps_row(self, fx: GitFixture) -> None:
        # A touched file that is on disk but unparseable is not a deletion:
        # update must refuse and preserve its baseline row.
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", BROKEN)  # still on disk, now unparseable
        with pytest.raises(IncompleteScanError, match=r"sub/w\.py could not be parsed"):
            fx.writer().update(
                fx.scorer(),
                base_ref=base,
                require_base=False,
                allow_ci_write=True,
                source=None,
            )
        assert Stored(fx.root).get("sub/w.py") is not None

    def test_reconcile_preserves_broken_file_baseline(self, fx: GitFixture) -> None:
        # Whole-tree reconcile must not prune a broken-on-disk file's baseline.
        fx.write("sub/w.py", GOOD)
        fx.write("sub/other.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.set_origin_main(base)  # reconcile resolves a base for rename provenance
        fx.write("sub/w.py", BROKEN)
        with pytest.raises(IncompleteScanError, match=r"sub/w\.py could not be parsed"):
            fx.writer().reconcile(fx.scorer(), allow_ci_write=True, source=None)
        assert Stored(fx.root).get("sub/w.py") is not None

    def test_reconcile_unresolvable_base_with_baseline_fails_closed(
        self, fx: GitFixture
    ) -> None:
        # reconcile without a resolvable base (no origin/main) and a baseline
        # present must fail closed -- not run with empty rename provenance and
        # launder a regressed rename as new.
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")  # no origin/main set -> merge-base unresolvable
        before = dict(Stored(fx.root).entries)
        outcome = fx.writer().reconcile(fx.scorer(), allow_ci_write=True, source=None)
        assert outcome.exit_code == 1
        assert any("cannot resolve base" in line for line in outcome.lines)
        assert Stored(fx.root).entries == before  # no write

    def test_update_unresolvable_base_with_baseline_fails_closed(
        self, fx: GitFixture
    ) -> None:
        # Parity with check: scoped update must not silently whole-tree-sweep on
        # an unresolvable base -- fail closed, baseline untouched.
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")
        fx.write("sub/other.py", WORSE)  # a new file a whole-tree sweep would add
        before = dict(Stored(fx.root).entries)
        outcome = fx.writer().update(
            fx.scorer(),
            base_ref="0" * 40,
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 1
        named = f"cannot resolve --base-ref {'0' * 40}"
        assert any(named in line for line in outcome.lines)
        assert Stored(fx.root).entries == before  # no whole-tree sweep

    def test_update_require_base_unresolvable_fails(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")
        outcome = fx.writer().update(
            fx.scorer(),
            base_ref="0" * 40,
            require_base=True,
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 1
        assert any("--require-base" in line for line in outcome.lines)

    def test_update_bootstrap_no_baseline_whole_tree(self, fx: GitFixture) -> None:
        # First-adoption (no in-tree baseline) still bootstraps the whole tree.
        fx.write("sub/w.py", GOOD)
        fx.commit("pre-adoption, no baseline")
        outcome = fx.writer().update(
            fx.scorer(),
            base_ref="0" * 40,
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 0
        assert Stored(fx.root).get("sub/w.py") is not None


class TestRelaxWaiver:
    """A relaxed, locked regression is waived by check."""

    def test_relax_then_check_waives(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", WORSE)  # regresses vs base
        relax = fx.writer().relax(
            fx.scorer(),
            "sub/w.py",
            justify="accepted debt",
            allow_ci_write=True,
            source="vox-x #1",
        )
        assert relax.exit_code == 0
        fx.commit("relax")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 0

    def test_relax_requires_justification(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")
        outcome = fx.writer().relax(
            fx.scorer(), "sub/w.py", justify="  ", allow_ci_write=True, source=None
        )
        assert outcome.exit_code == 1

    def test_relax_untracked_file_writes_no_relaxation(self, fx: GitFixture) -> None:
        # A file with no prior baseline entry has nothing to loosen: relax must
        # refuse, forge no "relaxed" audit line, and add no waivable pair.
        fx.write("sub/w.py", GOOD)  # no snapshot -> no baseline entry for w.py
        fx.commit("base")
        outcome = fx.writer().relax(
            fx.scorer(), "sub/w.py", justify="x", allow_ci_write=True, source=None
        )
        assert outcome.exit_code == 1
        hint = "oo update"
        assert any(hint in line or "oo reconcile" in line for line in outcome.lines)
        assert Stored(fx.root).get("sub/w.py") is None  # not added
        audit_path = fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl"
        assert not audit_path.exists() or "relaxed" not in audit_path.read_text()

    def test_relax_no_loosening_refuses(self, fx: GitFixture) -> None:
        # A file whose metrics all meet/beat its baseline has nothing to loosen:
        # relax refuses, writes no relaxed audit line, leaves the baseline as is.
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")  # baseline == current, nothing worse
        fx.commit("base")
        before = dict(Stored(fx.root).entries)
        outcome = fx.writer().relax(
            fx.scorer(), "sub/w.py", justify="x", allow_ci_write=True, source=None
        )
        assert outcome.exit_code == 1
        assert any("nothing to relax" in line for line in outcome.lines)
        assert Stored(fx.root).entries == before  # unchanged
        audit_path = fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl"
        assert not audit_path.exists() or "relaxed" not in audit_path.read_text()

    def test_historical_relaxation_does_not_waive_fresh_regression(
        self, fx: GitFixture
    ) -> None:
        # A relaxation committed at base must not bless a NEW regression that a
        # later --rebaseline merely re-locks to a worse value (S7 / gvr).
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.writer().relax(
            fx.scorer(),
            "sub/w.py",
            justify="historical",
            allow_ci_write=True,
            source=None,
        )
        base = fx.commit("adopt with historical relaxation")
        fx.write("sub/w.py", WORSE)  # fresh regression vs base
        fx.writer().rebaseline(
            fx.scorer(), reason="r", allow_ci_write=True, source=None
        )
        fx.commit("regress then rebaseline")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 1
        assert any("regression" in line for line in outcome.lines)

    def test_relax_records_only_loosened_metrics(self, fx: GitFixture) -> None:
        # --relax must record ONLY metrics that actually loosened, not every
        # metric on the file. Otherwise an untouched metric becomes waivable.
        fx.write("sub/w.py", WORSE)
        fx.snapshot("sub")
        fx.commit("base")
        current = fx.scorer().rows["sub/w.py"]
        # In-tree baseline == current except max_complexity is stricter (11
        # against 12, both over the limit of 10), so only max_complexity
        # loosens when we relax back to the current values.
        fx.write_baseline({"sub/w.py": {**current, "max_complexity": 11.0}})
        fx.writer().relax(
            fx.scorer(),
            "sub/w.py",
            justify="cc only",
            allow_ci_write=True,
            source=None,
        )
        entry = json.loads(
            (fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl")
            .read_text()
            .splitlines()[-1]
        )
        assert entry["verdict"] == "relaxed"
        assert set(entry["deltas"]["sub/w.py"]) == {"max_complexity"}

    def test_relaxing_one_metric_does_not_waive_another(self, fx: GitFixture) -> None:
        # Relax M1 (max_complexity); a fresh regression of M2 (encapsulation_ratio)
        # on the same file, though locked in-tree, must NOT be waived.
        fx.write("sub/w.py", WORSE)
        current = fx.scorer().rows["sub/w.py"]
        base_metrics = {
            **current,
            "max_complexity": current["max_complexity"] - 1,
            "encapsulation_ratio": current["encapsulation_ratio"] + 1,
        }
        # base commit carries a different file body so w.py lands in the diff;
        # its baseline blob is the hand-built stricter metrics.
        fx.write("sub/w.py", GOOD)
        fx.write_baseline({"sub/w.py": base_metrics})
        base = fx.commit("base with both metrics stricter")
        # HEAD: restore WORSE, lock in-tree baseline to current; relax ONLY M1.
        fx.write("sub/w.py", WORSE)
        fx.write_baseline({"sub/w.py": current})
        relaxed = {
            "verdict": "relaxed",
            "deltas": {
                "sub/w.py": {
                    "max_complexity": [
                        base_metrics["max_complexity"],
                        current["max_complexity"],
                    ]
                }
            },
        }
        fx.write(".punt-labs/oo-ratchet/oo-audit.jsonl", json.dumps(relaxed) + "\n")
        fx.commit("lock and relax cc only")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 1
        assert any("encapsulation_ratio" in line for line in outcome.lines)


class TestRenameCarry:
    """A renamed file inherits its predecessor's base entry (S8)."""

    def test_rename_regression_is_caught(self, fx: GitFixture) -> None:
        fx.write("sub/old.py", NEARLY_WORSE)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.move("sub/old.py", "sub/new.py")
        fx.write("sub/new.py", WORSE)  # worsened during rename
        # Lock the in-tree baseline to the current (worse) value so the only
        # possible failure is the vs-base regression carried from old.py.
        scorer = fx.scorer()
        fx.write_baseline(scorer.rows)
        fx.commit("rename and worsen")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 1
        joined = "\n".join(outcome.lines)
        assert "regression" in joined
        assert "not in baseline" not in joined

    def test_update_refuses_renamed_regression(self, fx: GitFixture) -> None:
        # update must carry the old baseline entry across a rename so a
        # regressed metric cannot be laundered as a brand-new file (S8).
        fx.write("sub/old.py", NEARLY_WORSE)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.move("sub/old.py", "sub/new.py")
        fx.write("sub/new.py", WORSE)  # regressed vs old.py's baseline
        outcome = fx.writer().update(
            fx.scorer(),
            base_ref=base,
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 1
        assert any("regressed" in line for line in outcome.lines)
        # the worse value was NOT written under the new path
        entry = Stored(fx.root).get("sub/new.py")
        assert entry is None or entry["max_complexity"] == 11.0

    def test_refused_rename_keeps_old_entry_and_still_refuses(
        self, fx: GitFixture
    ) -> None:
        # A refused rename must NOT drop the old baseline key -- otherwise a
        # second --update run has no carried base and launders the regression.
        fx.write("sub/old.py", NEARLY_WORSE)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.move("sub/old.py", "sub/new.py")
        fx.write("sub/new.py", WORSE)  # regressed vs old.py's carried baseline
        first = fx.writer().update(
            fx.scorer(),
            base_ref=base,
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert first.exit_code == 1
        # the old rename-source entry survives the refusal
        assert Stored(fx.root).get("sub/old.py") is not None
        assert Stored(fx.root).get("sub/new.py") is None
        # a second pass still refuses -- no laundering on run two
        second = fx.writer().update(
            fx.scorer(),
            base_ref=base,
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert second.exit_code == 1
        assert Stored(fx.root).get("sub/new.py") is None

    def test_rename_to_unparseable_target_keeps_old_entry(self, fx: GitFixture) -> None:
        # rename old->new where new is unparseable must NOT drop old's row: the
        # drop is gated on the target being parse-clean AND written.
        # Keep the target a near-copy of old so git still detects the rename.
        broken_similar = GOOD.replace('return "pos"', 'return "pos')  # unterminated
        fx.write("sub/old.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.move("sub/old.py", "sub/new.py")
        fx.write("sub/new.py", broken_similar)  # rename target is unparseable
        with pytest.raises(
            IncompleteScanError, match=r"sub/new\.py could not be parsed"
        ):
            fx.writer().update(
                fx.scorer(),
                base_ref=base,
                require_base=False,
                allow_ci_write=True,
                source=None,
            )
        assert Stored(fx.root).get("sub/old.py") is not None
        assert Stored(fx.root).get("sub/new.py") is None

    def test_reconcile_refuses_regressed_rename_and_keeps_carry(
        self, fx: GitFixture
    ) -> None:
        # reconcile's prune must be rename-aware: a renamed+regressed module is
        # refused (new not added, old carry not pruned), and a later --update
        # still refuses -- no laundering across reconcile.
        fx.write("sub/old.py", NEARLY_WORSE)
        fx.snapshot("sub")
        fork = fx.commit("fork")
        fx.set_origin_main(fork)  # reconcile resolves base via merge-base
        fx.move("sub/old.py", "sub/new.py")
        fx.write("sub/new.py", WORSE)  # regressed rename
        fx.commit("rename and regress")
        reconciled = fx.writer().reconcile(
            fx.scorer(), allow_ci_write=True, source=None
        )
        assert reconciled.exit_code == 1
        assert Stored(fx.root).get("sub/old.py") is not None  # carry preserved
        assert Stored(fx.root).get("sub/new.py") is None  # regression not added
        # a subsequent scoped update still refuses -- carry survived reconcile
        second = fx.writer().update(
            fx.scorer(),
            base_ref=fork,
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert second.exit_code == 1
        assert Stored(fx.root).get("sub/new.py") is None

    def test_reconcile_rename_to_unparseable_keeps_old_row(
        self, fx: GitFixture
    ) -> None:
        # reconcile must not prune a rename source whose target is present on
        # disk but unparseable -- the target counts as "present" even though it
        # is excluded from plan.current.
        broken_similar = GOOD.replace('return "pos"', 'return "pos')  # unterminated
        fx.write("sub/old.py", GOOD)
        fx.snapshot("sub")
        fork = fx.commit("fork")
        fx.set_origin_main(fork)
        fx.move("sub/old.py", "sub/new.py")
        fx.write("sub/new.py", broken_similar)  # rename target is unparseable
        fx.commit("rename to unparseable")
        with pytest.raises(
            IncompleteScanError, match=r"sub/new\.py could not be parsed"
        ):
            fx.writer().reconcile(fx.scorer(), allow_ci_write=True, source=None)
        assert Stored(fx.root).get("sub/old.py") is not None  # carry preserved


class TestCompleteness:
    """Whole-tree completeness enumerates from the scorer's own file set."""

    def test_missing_file_flagged_hidden_excluded(self, fx: GitFixture) -> None:
        fx.write("sub/good.py", GOOD)
        fx.write("sub/.hidden.py", WORSE)
        fx.write_baseline({})
        outcome = fx.ratchet().audit_completeness(fx.scorer())
        assert outcome.exit_code == 1
        joined = "\n".join(outcome.lines)
        assert "sub/good.py" in joined
        assert ".hidden.py" not in joined

    def test_unparseable_file_makes_the_audit_incomplete(self, fx: GitFixture) -> None:
        # The audit cannot tell whether an unparseable module is baselined, so
        # it stops instead of reporting the rest complete.
        fx.write("sub/good.py", GOOD)
        fx.write("sub/broken.py", BROKEN)
        fx.snapshot("sub")
        with pytest.raises(
            IncompleteScanError, match=r"sub/broken\.py could not be parsed"
        ):
            fx.ratchet().audit_completeness(fx.scorer())

    def test_complete_baseline_passes(self, fx: GitFixture) -> None:
        fx.write("sub/good.py", GOOD)
        fx.snapshot("sub")
        outcome = fx.ratchet().audit_completeness(fx.scorer())
        assert outcome.exit_code == 0


class TestCiWriteGuard:
    """Mutations refuse to run under GITHUB_ACTIONS without --allow-ci-write."""

    def test_update_blocked_in_ci(
        self, fx: GitFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        outcome = fx.writer().update(
            fx.scorer(),
            base_ref=base,
            require_base=False,
            allow_ci_write=False,
            source=None,
        )
        assert outcome.exit_code == 1
        assert any("GITHUB_ACTIONS" in line for line in outcome.lines)

    def test_update_allowed_with_flag_in_ci(
        self, fx: GitFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        outcome = fx.writer().update(
            fx.scorer(),
            base_ref=base,
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 0


class TestTouchedParseError:
    """A touched file that fails to parse fails loud, not silently."""

    def test_broken_touched_file_fails(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", BROKEN)  # now unparseable, still touched
        fx.commit("break")
        with pytest.raises(IncompleteScanError, match=r"sub/w\.py could not be parsed"):
            fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)


class TestGitFailClosed:
    """A failed git command fails closed — never a silent empty diff."""

    def test_diff_failure_raises(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", GOOD)
        fx.commit("base")
        with pytest.raises(GitError):
            fx.git().changes_since("refs/does/not/exist")

    def test_empty_diff_is_not_a_failure(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", GOOD)
        head = fx.commit("base")
        diff = fx.git().changes_since(head)  # HEAD vs work tree: no changes
        assert diff.touched == frozenset()

    def test_corrupt_base_baseline_raises_giterror(self, fx: GitFixture) -> None:
        # A non-JSON baseline blob at the base is a controlled GitError, not a
        # json traceback that crashes the gate.
        fx.write("sub/w.py", GOOD)
        fx.write_baseline({"sub/w.py": {"module_size": 5.0}})
        fx.commit("valid base")
        fx.write(".punt-labs/oo-ratchet/oo-baseline.json", "{ this is not json")
        head = fx.commit("corrupt the baseline blob")
        with pytest.raises(StateError):
            fx.committed().baseline_at(head)

    def test_non_utf8_base_baseline_blob_raises_giterror(self, fx: GitFixture) -> None:
        # A committed non-UTF8 baseline blob makes git show's text decode fail;
        # show_baseline must fail closed with GitError, not a traceback.
        fx.write("sub/w.py", GOOD)
        write_state(fx.root / ".punt-labs/oo-ratchet/oo-baseline.json", b"\xff\xfe\x00")
        head = fx.commit("non-utf8 baseline blob")
        with pytest.raises(GitError):
            fx.committed().baseline_at(head)

    def test_non_dict_base_baseline_raises_giterror(self, fx: GitFixture) -> None:
        # A committed baseline that is valid JSON but not an object (a list) is a
        # controlled GitError, not an AttributeError on .get().
        fx.write("sub/w.py", GOOD)
        fx.write(".punt-labs/oo-ratchet/oo-baseline.json", "[1, 2, 3]")
        head = fx.commit("non-dict baseline blob")
        with pytest.raises(StateError):
            fx.committed().baseline_at(head)

    def test_nested_non_dict_base_baseline_raises_giterror(
        self, fx: GitFixture
    ) -> None:
        # {"sub/w.py": "garbage"} passes the top-level dict check but the value is
        # not a metric dict; without the nested guard `metric not in "garbage"` is
        # a substring test that skips every metric -> fail-OPEN. Reject it.
        fx.write("sub/w.py", GOOD)
        fx.write(".punt-labs/oo-ratchet/oo-baseline.json", '{"sub/w.py": "garbage"}')
        head = fx.commit("nested non-dict baseline blob")
        with pytest.raises(StateError):
            fx.committed().baseline_at(head)

    def test_bool_metric_base_baseline_raises_giterror(self, fx: GitFixture) -> None:
        # A bool metric value (`true`) is an int subclass that would compare as
        # 0/1 -- fail-open. Reject it at the source with GitError.
        fx.write("sub/w.py", GOOD)
        fx.write(
            ".punt-labs/oo-ratchet/oo-baseline.json",
            '{"sub/w.py": {"module_size": true}}',
        )
        head = fx.commit("bool metric baseline blob")
        with pytest.raises(StateError):
            fx.committed().baseline_at(head)

    def test_nested_non_dict_base_baseline_fails_closed_via_cli(
        self, fx: GitFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # End-to-end: a nested-malformed base baseline must fail the gate, not let
        # a real regression pass. The in-tree baseline at HEAD is valid, so only
        # the base blob is malformed; the CLI catches the GitError as a controlled
        # non-zero.
        fx.write("sub/w.py", GOOD)
        fx.write(".punt-labs/oo-ratchet/oo-baseline.json", '{"sub/w.py": "garbage"}')
        base = fx.commit("nested non-dict base baseline")
        fx.snapshot("sub")  # overwrite with a valid in-tree baseline
        fx.write("sub/w.py", WORSE)  # a regression that must not slip through
        fx.commit("valid in-tree baseline and regress")
        monkeypatch.chdir(fx.root)
        assert main(["oo", "check", "sub", "--base-ref", base, "--require-base"]) == 1

    def test_absent_baseline_blob_at_valid_ref_is_none(self, fx: GitFixture) -> None:
        # A path genuinely missing at a readable commit is trusted absence.
        fx.write("sub/w.py", GOOD)  # no baseline committed
        head = fx.commit("base without baseline")
        assert fx.committed().baseline_at(head) is None
        assert fx.committed().audit_at(head) is None

    def test_git_error_on_show_is_not_silent_absence(self, fx: GitFixture) -> None:
        # A non-absence git failure (invalid object name) fails closed, not None:
        # git show errors without the "does not exist in" path signature.
        fx.write("sub/w.py", GOOD)
        fx.commit("base")
        with pytest.raises(GitError):
            fx.committed().baseline_at("nonexistent-ref-xyz")
        with pytest.raises(GitError):
            fx.committed().audit_at("nonexistent-ref-xyz")

    def test_git_degrades_to_none_without_a_repo(self) -> None:
        # A nonexistent start dir -> _root is None -> git commands must degrade
        # to None, never run against the process's ambient CWD (a real repo).
        gr = GitRepo(Path("/nonexistent-oo-ratchet-xyz"))
        assert gr.root is None
        assert gr.head() is None
        committed = GitCommittedState(gr, OO_BASELINE, OO_AUDIT)
        assert committed.baseline_at("HEAD") is None

    def test_corrupt_audit_line_is_controlled_nonzero(
        self, fx: GitFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A malformed in-tree OO audit log must surface as a clean non-zero exit
        # through the CLI, not a JSONDecodeError traceback.
        fx.write("sub/w.py", WORSE)
        fx.snapshot("sub")
        base = fx.commit("base")
        fx.write("sub/w.py", GOOD)  # improves vs base -> check reads the audit
        fx.snapshot("sub")
        fx.write(".punt-labs/oo-ratchet/oo-audit.jsonl", "<<<<<<< merge conflict\n")
        fx.commit("corrupt audit")
        monkeypatch.chdir(fx.root)
        assert main(["oo", "check", "sub", "--base-ref", base, "--require-base"]) == 1

    def test_corrupt_in_tree_baseline_is_controlled_nonzero(
        self, fx: GitFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A corrupt in-tree OO baseline must surface as a clean non-zero exit
        # through the CLI, not a JSONDecodeError traceback.
        fx.write("sub/w.py", GOOD)
        fx.write(".punt-labs/oo-ratchet/oo-baseline.json", "{ not valid json")
        fx.commit("corrupt baseline")
        monkeypatch.chdir(fx.root)
        result = main(["oo", "check", "sub"])
        assert result == 1


class TestBootstrap:
    """Base resolution and the O2 bootstrap / require-base rules."""

    def test_missing_base_baseline_is_bootstrap_pass(self, fx: GitFixture) -> None:
        # Genuine first-adoption: neither base nor origin/main tip has a baseline.
        fx.write(
            "sub/w.py", GOOD
        )  # no .punt-labs/oo-ratchet/oo-baseline.json committed
        base = fx.commit("base without baseline")
        fx.write("sub/w.py", WORSE)
        fx.commit("change")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 0

    def test_stale_branch_past_adoption_fails(self, fx: GitFixture) -> None:
        # Base forked before baseline adoption, but origin/main tip has one:
        # a stale branch that would launder a regression past the empty base.
        fx.write("sub/w.py", GOOD)
        fork = fx.commit("fork before adoption")
        fx.checkout_new("feature")
        fx.write("sub/w.py", WORSE)
        fx.commit("feature change")
        fx.checkout("main")
        fx.snapshot("sub")  # main adopts the baseline
        main_head = fx.commit("adopt baseline on main")
        fx.set_origin_main(main_head)
        fx.checkout("feature")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=fork, require_base=True)
        assert outcome.exit_code == 1
        assert any("predates baseline adoption" in line for line in outcome.lines)

    def test_absent_base_baseline_unresolvable_tip_with_baseline_fails(
        self, fx: GitFixture
    ) -> None:
        # Base has no baseline blob and origin/main is unresolvable, but an
        # in-tree baseline exists: cannot confirm first-adoption -> fail closed.
        # An unfetched origin/main must not read as "no tip baseline".
        fx.write("sub/w.py", GOOD)
        base = fx.commit("base without baseline")
        fx.write("sub/w.py", WORSE)
        fx.snapshot("sub")  # in-tree baseline now present
        fx.commit("add in-tree baseline")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=False)
        assert outcome.exit_code == 1
        assert any("origin/main" in line for line in outcome.lines)

    def test_unresolvable_base_with_require_fails(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")
        outcome = fx.ratchet().check(fx.scorer(), base_ref="0" * 40, require_base=True)
        assert outcome.exit_code == 1

    def test_unresolvable_base_with_baseline_fails_loud(self, fx: GitFixture) -> None:
        # Fail-closed: a stale/unfetched base with a baseline present must not
        # silently pass a local check.
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")
        outcome = fx.ratchet().check(fx.scorer(), base_ref="0" * 40, require_base=False)
        assert outcome.exit_code == 1
        named = f"cannot resolve --base-ref {'0' * 40}"
        assert any(named in line for line in outcome.lines)

    def test_unresolvable_base_no_baseline_is_bootstrap_pass(
        self, fx: GitFixture
    ) -> None:
        # Genuine first-adoption: no base AND no in-tree baseline.
        fx.write("sub/w.py", GOOD)
        fx.commit("pre-adoption")
        outcome = fx.ratchet().check(fx.scorer(), base_ref="0" * 40, require_base=False)
        assert outcome.exit_code == 0


class TestMergeBaseRange:
    """Merge-base range semantics for a multi-commit PR and a push to main."""

    def test_merge_base_catches_regression_in_earlier_pr_commit(
        self, fx: GitFixture
    ) -> None:
        """A multi-commit PR is diffed as a whole range, not its last commit.

        check-coupling's PR trigger computes the same merge-base. Unlike
        check-coupling, check-oo never had a ``HEAD~1``-only default to fall
        into -- ``GitRepo.resolve_base``
        always resolves ``base_ref=None`` to merge-base(origin/main, HEAD),
        so a regression in the FIRST commit of a PR, never re-touched by the
        LAST commit, is still inside that range and still caught. This test
        proves the negative directly: there is no HEAD~1-shaped hole here to
        fix.
        """
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fork = fx.commit("origin/main tip -- the PR's fork point")
        fx.set_origin_main(fork)

        fx.checkout_new("feature")
        fx.write("sub/w.py", WORSE)  # regression: first commit of the PR
        fx.commit("regress w.py (first commit of the PR)")
        fx.write("sub/unrelated.py", GOOD.replace("Widget", "Other"))
        fx.commit("touch an unrelated file (last commit of the PR)")

        # A HEAD~1-only view would see just the "touch unrelated file" commit
        # and never notice w.py regressed two commits back.
        outcome = fx.ratchet().check(fx.scorer(), base_ref=None, require_base=True)
        assert outcome.exit_code == 1
        assert any("regression" in line for line in outcome.lines)

    def test_merge_base_default_is_vacuous_immediately_after_a_push(
        self, fx: GitFixture
    ) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        before = fx.commit("pre-push tip of main")

        fx.write("sub/w.py", WORSE)
        fx.snapshot("sub")  # in-tree baseline is locked to the regressed value
        after = fx.commit("the pushed commit")

        # Simulate the push-job checkout: origin/main now points at the same
        # commit the local HEAD is on (fetched after the push landed).
        fx.set_origin_main(after)

        # Documented default (CLAUDE.md): base_ref=None resolves
        # merge-base(origin/main, HEAD) == HEAD == after, an empty diff
        # against the work tree, so a clean main passes trivially. This is why
        # CI passes an explicit base on pushes to main.
        vacuous = fx.ratchet().check(fx.scorer(), base_ref=None, require_base=True)
        assert vacuous.exit_code == 0
        assert any("trivial pass" in line for line in vacuous.lines)

        # With an explicit base, the pre-push tip (what CI passes as
        # ``--base-ref HEAD~1``), the diff is before..HEAD and the regression
        # is caught.
        caught = fx.ratchet().check(fx.scorer(), base_ref=before, require_base=True)
        assert caught.exit_code == 1
        assert any("regression" in line for line in caught.lines)


class TestBaselineRowRemoval:
    """Update and rebaseline drop rows of files no longer scored, and audit them."""

    def test_update_prunes_row_for_file_born_and_deleted_in_branch(
        self, fx: GitFixture
    ) -> None:
        # A file created and deleted inside the branch never appears in the
        # merge-base diff, yet its baseline row must leave with it.
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")
        rows = json.loads(
            (fx.root / ".punt-labs/oo-ratchet/oo-baseline.json").read_text()
        )
        rows["sub/gone.py"] = dict(rows["sub/w.py"])
        fx.write_baseline(rows)
        outcome = fx.writer().update(
            fx.scorer(),
            base_ref="HEAD",
            require_base=False,
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 0
        assert Stored(fx.root).get("sub/gone.py") is None
        assert "  files removed:  1" in outcome.lines
        last = (
            (fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl")
            .read_text()
            .splitlines()[-1]
        )
        assert json.loads(last)["removed"] == ["sub/gone.py"]

    def test_rebaseline_audit_names_the_rows_it_removes(self, fx: GitFixture) -> None:
        # A rebaseline replaces the whole baseline, dropping the row of every
        # file no longer scored; the audit line must name them, not claim [].
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")
        rows = json.loads(
            (fx.root / ".punt-labs/oo-ratchet/oo-baseline.json").read_text()
        )
        rows["sub/gone.py"] = dict(rows["sub/w.py"])
        fx.write_baseline(rows)
        outcome = fx.writer().rebaseline(
            fx.scorer(), reason="r", allow_ci_write=True, source=None
        )
        assert outcome.exit_code == 0
        assert Stored(fx.root).get("sub/gone.py") is None
        last = (
            (fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl")
            .read_text()
            .splitlines()[-1]
        )
        entry = json.loads(last)
        assert entry["verdict"] == "rebaseline"
        assert entry["removed"] == ["sub/gone.py"]


class TestRebaselineFilesGuards:
    """Input guards of --rebaseline-files."""

    def test_missing_reason_errors_before_scoring(
        self,
        fx: GitFixture,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # Regression guard for the ordering contract: --reason must be
        # checked before Scorer is even constructed, mirroring the coupling
        # ratchet's guard. Stubbing Scorer to raise proves the ordering: the
        # reason check fails first, so the stub is never invoked.
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")

        def _must_not_construct(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("Scorer must not be constructed before --reason")

        monkeypatch.setattr(cli_module, "Scorer", _must_not_construct)
        monkeypatch.chdir(fx.root)
        assert main(["oo", "rebaseline", "sub", "--file", "sub/w.py"]) == 2
        assert "Missing option '--reason'" in capsys.readouterr().err

    def test_absolute_request_path_lands_on_existing_relative_key(
        self, fx: GitFixture
    ) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")
        fx.commit("base")

        fx.write("sub/w.py", MODEST)  # inside every limit: nothing refuses it
        absolute_request = str(fx.root / "sub" / "w.py")

        outcome = fx.writer().rebaseline_files(
            fx.scorer(),
            [absolute_request],
            reason="x",
            allow_ci_write=True,
            source=None,
        )

        assert outcome.exit_code == 0
        entries = Stored(fx.root).entries
        assert entries["sub/w.py"]["max_complexity"] == 3.0  # existing relative key
        assert absolute_request not in entries  # no duplicate absolute key


def _branchy(ifs: int) -> str:
    """Return a module with max_complexity ``ifs + 1`` and excess ``ifs - 4``.

    The six trivial functions keep max_params under 4 and add no excess, so
    the branchy function's two complexity metrics are the only ones that can
    be over target.
    """
    body = "".join(f"    if n == {i}:\n        return {i}\n" for i in range(ifs))
    trivial = "".join(f"\n\ndef t{i}() -> int:\n    return {i}\n" for i in range(6))
    return (
        "from __future__ import annotations\n\n\n"
        f"def pick(n: int) -> int:\n{body}    return -1\n{trivial}"
    )


# init_violations 1 (an explicit __init__ on a non-dataclass): outside its
# target of 0. Same label() as GOOD's: max_complexity 1.
INIT_BASE = '''from __future__ import annotations


class Widget:
    """A widget."""

    _n: int

    def __init__(self, n: int) -> None:
        self._n = n

    def label(self) -> str:
        return "pos"
'''

# Construct in __new__: init_violations improves 1 -> 0, while label() gains
# nesting so max_complexity rises 1 -> 3, inside its limit of 10.
INIT_FIXED_COMPLEXITY_UP = MODEST

# Two explicit __init__ classes: init_violations 2, label() as MODEST.
INIT_TWICE = (
    INIT_BASE.replace(
        'return "pos"',
        'if self._n > 0:\n            if self._n > 10:\n                return "big"\n'
        '            return "pos"\n        return "neg"',
    )
    + """

class Gadget:
    \"\"\"A gadget.\"\"\"

    _n: int

    def __init__(self, n: int) -> None:
        self._n = n
"""
)


class TestRebaselineFilesBless:
    """--rebaseline-files refuses a metric only if it is over target AND worse."""

    def test_change_inside_the_limit_is_blessed_and_subsequent_check_passes(
        self, fx: GitFixture
    ) -> None:
        fx.write("sub/w.py", GOOD)
        fx.snapshot("sub")  # max_complexity 1
        base = fx.commit("base")

        fx.write("sub/w.py", MODEST)  # max_complexity 1 -> 3, inside the limit of 10
        bless = fx.writer().rebaseline_files(
            fx.scorer(),
            ["sub/w.py"],
            reason="accepted",
            allow_ci_write=True,
            source=None,
        )
        assert bless.exit_code == 0
        recorded = Stored(fx.root).get("sub/w.py")
        assert recorded is not None
        assert recorded["max_complexity"] == 3.0
        lines = (
            (fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl").read_text().splitlines()
        )
        assert len(lines) == 1
        entry = json.loads(lines[0])
        assert entry["verdict"] == "rebaseline-files"
        assert entry["reason"] == "accepted"
        # Nothing got worse and nothing got better: the bless waives nothing.
        assert entry["deltas"] == {}
        assert entry["improved"] == {}
        assert entry["files_regressed"] == 0

        fx.commit("bless")
        outcome = fx.ratchet().check(fx.scorer(), base_ref=base, require_base=True)
        assert outcome.exit_code == 0

    def test_over_cap_and_regressed_metric_is_refused(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", _branchy(11))  # max_complexity 12, over the cap of 10
        fx.snapshot("sub")
        before = dict(Stored(fx.root).entries)
        fx.commit("base")

        # max_complexity 12 -> 14 and complexity_excess 7 -> 9: over cap and worse
        fx.write("sub/w.py", _branchy(13))
        outcome = fx.writer().rebaseline_files(
            fx.scorer(),
            ["sub/w.py"],
            reason="x",
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 1
        refusal = "\n".join(outcome.lines)
        assert "max_complexity=" in refusal, refusal
        assert "complexity_excess=" in refusal, refusal
        assert "max_params" not in refusal, refusal
        assert Stored(fx.root).entries == before
        audit = fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl"
        assert "rebaseline-files" not in (audit.read_text() if audit.exists() else "")

    def test_over_cap_unchanged_metric_carries_forward(self, fx: GitFixture) -> None:
        fx.write("sub/w.py", _branchy(11))  # max_complexity 12, already over cap
        fx.snapshot("sub")
        old_size = Stored(fx.root).entries["sub/w.py"]["module_size"]
        fx.commit("base")

        # Unrelated edit; max_complexity stays 12, so it is carried, not refused.
        fx.write("sub/w.py", _branchy(11) + "\n\nVALUE = 1\n")
        outcome = fx.writer().rebaseline_files(
            fx.scorer(),
            ["sub/w.py"],
            reason="x",
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 0
        assert "    sub/w.py" in outcome.lines, outcome.lines
        recorded = Stored(fx.root).get("sub/w.py")
        assert recorded is not None
        assert recorded["max_complexity"] == 12.0
        assert recorded["module_size"] != old_size  # the edit was written
        assert recorded["module_size"] == fx.scorer().rows["sub/w.py"]["module_size"]
        audit_lines = (
            (fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl").read_text().splitlines()
        )
        assert json.loads(audit_lines[-1])["verdict"] == "rebaseline-files"

    def test_new_file_with_no_baseline_entry_over_cap_is_refused(
        self, fx: GitFixture
    ) -> None:
        fx.write("sub/existing.py", GOOD)
        fx.snapshot("sub")  # baseline covers existing.py only
        before = dict(Stored(fx.root).entries)
        fx.commit("base")

        fx.write("sub/new.py", _branchy(11))  # never baselined; over the cap
        outcome = fx.writer().rebaseline_files(
            fx.scorer(),
            ["sub/new.py"],
            reason="x",
            allow_ci_write=True,
            source=None,
        )
        assert outcome.exit_code == 1
        refusal = "\n".join(outcome.lines)
        assert "max_complexity=" in refusal, refusal
        assert "complexity_excess=" in refusal, refusal
        assert "max_params" not in refusal, refusal
        assert Stored(fx.root).entries == before
        audit = fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl"
        assert "rebaseline-files" not in (audit.read_text() if audit.exists() else "")

    def test_improved_metric_is_not_waivable_for_a_later_regression(
        self, fx: GitFixture
    ) -> None:
        """An improved metric in a bless is not a waiver for its later regression.

        max_complexity rises inside its limit, which needs no waiver;
        init_violations improves 1 -> 0 in the same bless. A later commit
        regresses init_violations again: check() must report REGRESSED, not
        RELAXED.
        """
        fx.write("sub/w.py", INIT_BASE)
        fx.snapshot("sub")  # init_violations 1, max_complexity 1
        before_bless = fx.commit("base")

        fx.write("sub/w.py", INIT_FIXED_COMPLEXITY_UP)
        bless = fx.writer().rebaseline_files(
            fx.scorer(),
            ["sub/w.py"],
            reason="complexity up, init fixed",
            allow_ci_write=True,
            source=None,
        )
        assert bless.exit_code == 0
        recorded = Stored(fx.root).get("sub/w.py")
        assert recorded is not None
        assert recorded["max_complexity"] == 3.0
        assert recorded["init_violations"] == 0.0
        fx.commit("bless")

        # Later: two explicit __init__ classes, init_violations 2, worse than
        # the pre-bless 1. The baseline is re-locked to that value, so only a
        # waiver in the bless audit entry could turn REGRESSED into RELAXED.
        fx.write("sub/w.py", INIT_TWICE)
        fx.snapshot("sub")
        fx.commit("two __init__ classes")

        # Base is BEFORE the bless, so the bless audit entry is in range.
        outcome = fx.ratchet().check(
            fx.scorer(), base_ref=before_bless, require_base=True
        )
        assert outcome.exit_code == 1, outcome.lines
        assert any(
            "init_violations" in line and "REGRESSED" in line for line in outcome.lines
        ), outcome.lines
        assert not any(
            "init_violations" in line and "RELAXED" in line for line in outcome.lines
        )
        # The rise inside the limit is no regression, so it has no waiver to show.
        assert any(
            "max_complexity" in line and "PASS" in line for line in outcome.lines
        ), outcome.lines
