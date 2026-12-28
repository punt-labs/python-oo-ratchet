"""A whole-source write keeps the rows its source leaves out (PL-604, PL-2517).

``rebaseline`` (OO and coupling) and ``reconcile`` (OO) write a row for every
file of the scored source. A recorded file outside the source keeps its row
unchanged, so one baseline can hold several packages,
each reset by its own run, and no file stops being gated. ``rebaseline`` also
requires a non-blank ``--reason`` and audits every changed metric (PL-677).
"""

from __future__ import annotations

import json
import os
import subprocess
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from tests.oo.test_oo_ratchet import BROKEN, GOOD, WORSE, GitFixture
from tests.programs import program

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.slow

OO_STATE = ".punt-labs/oo-ratchet/oo-baseline.json"
OO_AUDIT = ".punt-labs/oo-ratchet/oo-audit.jsonl"
COUPLING_STATE = ".punt-labs/oo-ratchet/coupling-baseline.json"
COUPLING_AUDIT = ".punt-labs/oo-ratchet/coupling-audit.jsonl"


@pytest.fixture
def fx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GitFixture:
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    fixture = GitFixture(tmp_path / "work")
    fixture.write("pkg/__init__.py", "")
    fixture.write("pkg/a.py", GOOD)
    fixture.write("pkg/sub/__init__.py", "")
    fixture.write("pkg/sub/b.py", "from pkg import a\n" + GOOD)
    return fixture


def _rows(fx: GitFixture, state: str) -> dict[str, object]:
    data: dict[str, object] = json.loads((fx.root / state).read_text())
    return data.get("files", data)  # type: ignore[return-value]


def _audit(fx: GitFixture, audit: str) -> list[dict[str, object]]:
    lines = (fx.root / audit).read_text().splitlines()
    return [json.loads(line) for line in lines]


def _seat(fx: GitFixture, gate: str) -> str:
    assert main([gate, "rebaseline", "pkg", "--reason", "seed"]) == 0
    return fx.commit("seed")


def _usage_error(argv: list[str], capsys: pytest.CaptureFixture[str]) -> int:
    """Return the exit code of a refused call; stderr names the refusal."""
    capsys.readouterr()
    code = main(argv)
    out = capsys.readouterr()
    first = out.err.splitlines()[0]
    assert first.startswith("oo-ratchet"), out.err
    assert ": error: " in first, out.err
    assert out.out == ""
    return code


def _two_packages(fx: GitFixture, gate: str) -> str:
    """Record ``pkg`` and a second package ``svc`` in one baseline; commit."""
    fx.write("svc/__init__.py", "")
    fx.write("svc/c.py", GOOD)
    assert main([gate, "rebaseline", "pkg", "--reason", "seed"]) == 0
    fx.set_origin_main(fx.commit("seed pkg"))
    assert main([gate, "update", "svc"]) == 0
    return fx.commit("seed svc")


class TestRowsOutsideTheSourceAreKept:
    """A reset writes the rows of its source and keeps every other row.

    One baseline may hold several packages (lux records ``punt_lux`` and
    ``punt_service``), each reset by its own run (PL-2517).
    """

    @pytest.mark.parametrize(
        ("gate", "state", "audit"),
        [("oo", OO_STATE, OO_AUDIT), ("coupling", COUPLING_STATE, COUPLING_AUDIT)],
    )
    def test_rebaseline_of_one_package(
        self,
        fx: GitFixture,
        capsys: pytest.CaptureFixture[str],
        gate: str,
        state: str,
        audit: str,
    ) -> None:
        _two_packages(fx, gate)
        before = _rows(fx, state)
        fx.write("pkg/a.py", "from pkg.sub import b\n" + WORSE)
        capsys.readouterr()
        code = main([gate, "rebaseline", "pkg", "--reason", "new scorer"])
        out = capsys.readouterr().out
        assert code == 0, out
        after = _rows(fx, state)
        assert after["svc/c.py"] == before["svc/c.py"]
        assert after["svc/__init__.py"] == before["svc/__init__.py"]
        assert after["pkg/a.py"] != before["pkg/a.py"]
        assert "2 row(s) outside this source kept" in out
        entry = _audit(fx, audit)[-1]
        assert entry["verdict"] == "rebaseline"
        assert not entry.get("removed")

    @pytest.mark.parametrize("gate", ["oo", "coupling"])
    def test_each_package_in_turn(self, fx: GitFixture, gate: str) -> None:
        """The upgrade path: one reset per package records every row."""
        _two_packages(fx, gate)
        state = OO_STATE if gate == "oo" else COUPLING_STATE
        assert main([gate, "rebaseline", "pkg", "--reason", "upgrade"]) == 0
        assert main([gate, "rebaseline", "svc", "--reason", "upgrade"]) == 0
        assert set(_rows(fx, state)) == {
            "pkg/__init__.py",
            "pkg/a.py",
            "pkg/sub/__init__.py",
            "pkg/sub/b.py",
            "svc/__init__.py",
            "svc/c.py",
        }

    @pytest.mark.parametrize("target", ["pkg/sub", "pkg/a.py"])
    def test_a_narrower_source_resets_only_its_rows(
        self, fx: GitFixture, target: str
    ) -> None:
        _seat(fx, "oo")
        before = _rows(fx, OO_STATE)
        fx.write("pkg/a.py", WORSE)
        fx.write("pkg/sub/b.py", WORSE)
        assert main(["oo", "rebaseline", target, "--reason", "x"]) == 0
        after = _rows(fx, OO_STATE)
        changed = {path for path in before if after[path] != before[path]}
        assert changed == {"pkg/sub/b.py" if target == "pkg/sub" else "pkg/a.py"}
        assert set(after) == set(before)

    def test_oo_reconcile_of_one_package(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        fx.set_origin_main(_two_packages(fx, "oo"))
        before = _rows(fx, OO_STATE)
        capsys.readouterr()
        assert main(["oo", "reconcile", "pkg"]) == 0
        assert "2 row(s) outside this source kept" in capsys.readouterr().out
        assert _rows(fx, OO_STATE) == before

    def test_a_source_with_no_python_file_says_it_reset_nothing(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _two_packages(fx, "oo")
        before = _rows(fx, OO_STATE)
        (fx.root / "docs").mkdir()
        capsys.readouterr()
        assert main(["oo", "rebaseline", "docs", "--reason", "x"]) == 0
        out = capsys.readouterr().out
        assert "no file was scored in this source; no row was reset" in out
        assert _rows(fx, OO_STATE) == before

    @pytest.mark.parametrize("verb", [["reconcile"], ["rebaseline", "--reason", "x"]])
    def test_a_file_renamed_in_the_other_package_keeps_its_row(
        self, fx: GitFixture, verb: list[str]
    ) -> None:
        """The other package's own run carries the row to the new name.

        Dropped here, the renamed file would be recorded as new, worse scores
        and all.
        """
        fx.set_origin_main(_two_packages(fx, "oo"))
        subprocess.run(
            [program("git"), "mv", "svc/c.py", "svc/d.py"], cwd=fx.root, check=True
        )
        leaky = GOOD.replace("self._n = n", "self._n = n\n        self.shown = n")
        assert leaky != GOOD
        fx.write("svc/d.py", leaky)
        fx.commit("rename and worsen")
        assert main(["oo", verb[0], "pkg", *verb[1:]]) == 0
        assert "svc/c.py" in _rows(fx, OO_STATE)
        assert main(["oo", "reconcile", "svc"]) == 1
        assert "svc/d.py" not in _rows(fx, OO_STATE)

    def test_a_file_moved_into_the_source_is_compared_with_its_old_row(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The old row, outside the source, is carried, not counted as kept."""
        fx.set_origin_main(_two_packages(fx, "oo"))
        subprocess.run(
            [program("git"), "mv", "svc/c.py", "pkg/c.py"], cwd=fx.root, check=True
        )
        fx.commit("move into pkg")
        capsys.readouterr()
        assert main(["oo", "reconcile", "pkg"]) == 0
        assert "1 row(s) outside this source kept" in capsys.readouterr().out
        rows = _rows(fx, OO_STATE)
        assert "pkg/c.py" in rows
        assert "svc/c.py" not in rows

    def test_a_reset_that_only_removes_rows_reports_them(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Every file of the source is gone: the rows go, and the report says so."""
        _two_packages(fx, "oo")
        (fx.root / "svc/c.py").unlink()
        (fx.root / "svc/__init__.py").unlink()
        capsys.readouterr()
        assert main(["oo", "rebaseline", "svc", "--reason", "x"]) == 0
        out = capsys.readouterr().out
        assert "rows removed: 2" in out
        assert "no row was reset" not in out
        assert not [key for key in _rows(fx, OO_STATE) if key.startswith("svc/")]

    @pytest.mark.parametrize("verb", [["reconcile"], ["rebaseline", "--reason", "x"]])
    def test_a_second_spelling_of_a_scored_file_is_not_kept(
        self, fx: GitFixture, verb: list[str]
    ) -> None:
        """A row keyed ``./pkg/a.py`` names a file the run scored as ``pkg/a.py``."""
        fx.set_origin_main(_two_packages(fx, "oo"))
        state = fx.root / OO_STATE
        data = json.loads(state.read_text())
        rows = data.get("files", data)
        rows["./pkg/a.py"] = dict(rows["pkg/a.py"])
        state.write_text(json.dumps(data))
        assert main(["oo", verb[0], "pkg", *verb[1:]]) == 0
        assert "./pkg/a.py" not in _rows(fx, OO_STATE)

    def test_coupling_reset_of_part_of_a_package_is_refused(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An import count is a score of a module in its whole package."""
        _seat(fx, "coupling")
        before = (fx.root / COUPLING_STATE).read_text()
        fx.write("pkg/loose/deep/e.py", GOOD)
        for target in ("pkg/sub", "pkg/a.py", "pkg/loose/deep"):
            capsys.readouterr()
            assert main(["coupling", "rebaseline", target, "--reason", "x"]) == 2
            assert "part of a package" in capsys.readouterr().out
        assert (fx.root / COUPLING_STATE).read_text() == before

    def test_deleted_file_row_is_still_dropped(self, fx: GitFixture) -> None:
        """A row whose file is gone from disk is dropped."""
        _seat(fx, "oo")
        (fx.root / "pkg/a.py").unlink()
        assert main(["oo", "rebaseline", "pkg", "--reason", "drop a"]) == 0
        assert "pkg/a.py" not in _rows(fx, OO_STATE)
        assert _audit(fx, OO_AUDIT)[-1]["removed"] == ["pkg/a.py"]


class TestReasonRequired:
    """``rebaseline`` without a non-blank ``--reason`` is a usage error."""

    @pytest.mark.parametrize("gate", ["oo", "coupling"])
    @pytest.mark.parametrize("reason", [[], ["--reason", "  "]])
    def test_refused(
        self,
        fx: GitFixture,
        gate: str,
        reason: list[str],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _seat(fx, gate)
        state = OO_STATE if gate == "oo" else COUPLING_STATE
        before = (fx.root / state).read_text()
        fx.write("pkg/a.py", WORSE)
        assert _usage_error([gate, "rebaseline", "pkg", *reason], capsys) == 2
        assert (fx.root / state).read_text() == before


class TestAuditCarriesReasonAndDeltas:
    """The rebaseline audit line names the reason and every changed metric."""

    def test_oo(self, fx: GitFixture) -> None:
        _seat(fx, "oo")
        fx.write("pkg/a.py", WORSE)
        assert main(["oo", "rebaseline", "pkg", "--reason", "accept a"]) == 0
        entry = _audit(fx, OO_AUDIT)[-1]
        assert entry["verdict"] == "rebaseline"
        assert entry["reason"] == "accept a"
        deltas = entry["deltas"]
        assert isinstance(deltas, dict)
        assert set(deltas) == {"pkg/a.py"}
        for before, after in deltas["pkg/a.py"].values():
            assert before != after
        assert entry["files_regressed"] == 1

    def test_coupling(self, fx: GitFixture) -> None:
        _seat(fx, "coupling")
        fx.write("pkg/a.py", "from pkg.sub import b\n" + GOOD)
        assert main(["coupling", "rebaseline", "pkg", "--reason", "accept a"]) == 0
        entry = _audit(fx, COUPLING_AUDIT)[-1]
        assert entry["reason"] == "accept a"
        deltas = entry["deltas"]
        assert isinstance(deltas, dict)
        assert "pkg/a.py" in deltas


class TestUnparseableRowKept:
    """A reset never drops the row of a recorded file that fails to parse."""

    @pytest.mark.parametrize("gate", ["oo", "coupling"])
    def test_refused_and_row_kept(
        self,
        fx: GitFixture,
        gate: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _seat(fx, gate)
        state = OO_STATE if gate == "oo" else COUPLING_STATE
        before = (fx.root / state).read_text()
        fx.write("pkg/a.py", BROKEN)
        capsys.readouterr()
        # The scan is incomplete: the command refuses it with exit 2.
        assert main([gate, "rebaseline", "pkg", "--reason", "x"]) == 2
        assert "pkg/a.py could not be parsed" in capsys.readouterr().err
        assert (fx.root / state).read_text() == before


class TestBlessReasonRequired:
    """``rebaseline --file`` without a non-blank ``--reason`` exits 2 too."""

    @pytest.mark.parametrize("gate", ["oo", "coupling"])
    @pytest.mark.parametrize("reason", [[], ["--reason", "  "]])
    def test_refused(
        self,
        fx: GitFixture,
        gate: str,
        reason: list[str],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _seat(fx, gate)
        argv = [gate, "rebaseline", "pkg", "--file", "pkg/a.py", *reason]
        assert _usage_error(argv, capsys) == 2


needs_permissions = pytest.mark.skipif(
    os.geteuid() == 0, reason="root reads a mode-000 directory"
)


@needs_permissions
class TestUnreadableDirectoryIsNotDeleted:
    """A directory the scan cannot read fails the gate; no row is dropped."""

    @pytest.mark.parametrize("gate", ["oo", "coupling"])
    def test_rebaseline_fails_as_unreadable(
        self,
        fx: GitFixture,
        gate: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _seat(fx, gate)
        state = OO_STATE if gate == "oo" else COUPLING_STATE
        before = (fx.root / state).read_text()
        locked = fx.root / "pkg/sub"
        locked.chmod(0)
        capsys.readouterr()
        try:
            assert main([gate, "rebaseline", "pkg", "--reason", "again"]) == 2
        finally:
            locked.chmod(0o755)
        assert "Permission denied" in capsys.readouterr().err
        assert (fx.root / state).read_text() == before

    def test_reconcile_fails_as_unreadable(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        fx.set_origin_main(_seat(fx, "oo"))
        before = (fx.root / OO_STATE).read_text()
        locked = fx.root / "pkg/sub"
        locked.chmod(0)
        capsys.readouterr()
        try:
            assert main(["oo", "reconcile", "pkg"]) == 2
        finally:
            locked.chmod(0o755)
        assert "Permission denied" in capsys.readouterr().err
        assert (fx.root / OO_STATE).read_text() == before


class TestCaseOnlyRename:
    """A file renamed only in case is gone under its old name."""

    def _rename(self, fx: GitFixture) -> None:
        subprocess.run(
            [program("git"), "mv", "pkg/a.py", "pkg/A.py"], cwd=fx.root, check=True
        )

    def test_rebaseline(self, fx: GitFixture) -> None:
        _seat(fx, "oo")
        self._rename(fx)
        assert main(["oo", "rebaseline", "pkg", "--reason", "rename"]) == 0
        rows = _rows(fx, OO_STATE)
        assert "pkg/A.py" in rows
        assert "pkg/a.py" not in rows

    def test_reconcile(self, fx: GitFixture) -> None:
        fx.set_origin_main(_seat(fx, "oo"))
        self._rename(fx)
        assert main(["oo", "reconcile", "pkg"]) == 0
        assert "pkg/a.py" not in _rows(fx, OO_STATE)


class TestFirstBaselineNeedsNoReason:
    """Creating the first baseline discards nothing, so ``update`` needs no reason.

    ``rebaseline`` always takes ``--reason``, the first baseline included.
    """

    @pytest.mark.parametrize("gate", ["oo", "coupling"])
    def test_metric_gates(
        self, fx: GitFixture, gate: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        state = OO_STATE if gate == "oo" else COUPLING_STATE
        assert _usage_error([gate, "rebaseline", "pkg"], capsys) == 2
        assert not (fx.root / state).exists()
        assert main([gate, "update", "pkg"]) == 0
        audit = OO_AUDIT if gate == "oo" else COUPLING_AUDIT
        assert _audit(fx, audit)[-1].get("reason") is None

    def test_suppressions(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        state = ".punt-labs/oo-ratchet/suppression-baseline.json"
        assert _usage_error(["suppressions", "rebaseline", "pkg"], capsys) == 2
        assert not (fx.root / state).exists()
        assert main(["suppressions", "update", "pkg"]) == 0
        audit = ".punt-labs/oo-ratchet/suppression-audit.jsonl"
        assert _audit(fx, audit)[-1].get("reason") is None

    @pytest.mark.usefixtures("fx")
    def test_suppressions_later_needs_one(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["suppressions", "update", "pkg"]) == 0
        assert _usage_error(["suppressions", "rebaseline", "pkg"], capsys) == 2


class TestEmptyPathList:
    """``rebaseline --file ""`` names no file: a usage error."""

    @pytest.mark.parametrize("gate", ["oo", "coupling"])
    def test_exit_2(
        self, fx: GitFixture, gate: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seat(fx, gate)
        argv = [gate, "rebaseline", "pkg", "--file", "", "--reason", "x"]
        assert _usage_error(argv, capsys) == 2


class TestRefusedFileNamesTheVerbThatRecordsIt:
    """A ``rebaseline --file`` refused for a score over target says what to run."""

    def test_a_file_that_joins_an_import_circle(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        fx.set_origin_main(_seat(fx, "coupling"))
        fx.write("pkg/a.py", "from pkg.sub import b\n" + GOOD)
        bless = ["coupling", "rebaseline", "pkg", "--file", "pkg/a.py"]
        capsys.readouterr()
        assert main([*bless, "--reason", "circle"]) == 1
        out = capsys.readouterr().out
        assert "circular_imports=1 fails == 0" in out
        assert "`coupling relax --file PATH --justify TEXT`" in out
        relax = ["coupling", "relax", "pkg", "--justify", "circle", "--file"]
        assert main([*relax, "pkg/a.py"]) == 0
        assert main([*relax, "pkg/sub/b.py"]) == 0
        assert main(["coupling", "check", "pkg"]) == 0

    def test_a_row_that_lacks_a_metric_an_upgrade_added(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        branches = "".join(f"    if x == {i}:\n        return {i}\n" for i in range(14))
        fx.write(
            "pkg/a.py",
            "from __future__ import annotations\n\n\n"
            f"def f(x: int) -> int:\n{branches}    return 0\n",
        )
        _seat(fx, "oo")
        state = fx.root / OO_STATE
        data = json.loads(state.read_text())
        del data.get("files", data)["pkg/a.py"]["complexity_excess"]
        state.write_text(json.dumps(data))
        bless = ["oo", "rebaseline", "pkg", "--file", "pkg/a.py", "--reason", "upgrade"]
        capsys.readouterr()
        assert main(bless) == 1
        out = capsys.readouterr().out
        assert "lacks complexity_excess and no base commit resolves" in out
        assert "rebaseline --reason TEXT, without --file" in out
        assert main(["oo", "rebaseline", "pkg", "--reason", "upgrade"]) == 0
        row = _rows(fx, OO_STATE)["pkg/a.py"]
        assert isinstance(row, dict)
        assert row["complexity_excess"] == 10.0
