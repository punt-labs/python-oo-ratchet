"""A whole-tree write refuses a source that covers part of the baseline (PL-604).

``rebaseline`` (OO and coupling) and ``reconcile`` (OO) rewrite every row
from the scored source. Given a path that covers only part of the recorded
baseline they used to drop every other row and exit 0, turning the gate off
for those files. They now refuse with exit 2 and write nothing. ``rebaseline``
also requires a non-blank ``--reason`` and audits every changed metric
(PL-677).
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


class TestPartialSourceRefused:
    """A source that leaves recorded files out refuses; nothing is written."""

    @pytest.mark.parametrize("target", ["pkg/sub", "pkg/a.py"])
    def test_oo_rebaseline(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str], target: str
    ) -> None:
        _seat(fx, "oo")
        before = (fx.root / OO_STATE).read_text()
        capsys.readouterr()
        code = main(["oo", "rebaseline", target, "--reason", "x"])
        out = capsys.readouterr().out
        assert code == 2, out
        assert "rebaseline --file PATH --reason TEXT" in out
        assert (fx.root / OO_STATE).read_text() == before

    def test_oo_reconcile(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        fx.set_origin_main(_seat(fx, "oo"))
        before = (fx.root / OO_STATE).read_text()
        capsys.readouterr()
        code = main(["oo", "reconcile", "pkg/sub"])
        out = capsys.readouterr().out
        assert code == 2, out
        assert "pkg/a.py" in out
        assert (fx.root / OO_STATE).read_text() == before

    def test_coupling_rebaseline(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seat(fx, "coupling")
        before = (fx.root / COUPLING_STATE).read_text()
        capsys.readouterr()
        code = main(["coupling", "rebaseline", "pkg/sub", "--reason", "x"])
        out = capsys.readouterr().out
        assert code == 2, out
        assert "rebaseline --file PATH --reason TEXT" in out
        assert (fx.root / COUPLING_STATE).read_text() == before

    def test_deleted_file_row_is_still_dropped(self, fx: GitFixture) -> None:
        """A row whose file is gone from disk is not a coverage gap."""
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


def test_the_refusal_names_both_ways_forward(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    _seat(fx, "oo")
    capsys.readouterr()
    assert main(["oo", "rebaseline", "pkg/sub", "--reason", "x"]) == 2
    out = capsys.readouterr().out
    assert "outside this source" in out
    assert "check ignores them" in out
    assert "pkg/a.py" in out
