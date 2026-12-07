"""A whole-tree write refuses a source that covers part of the baseline (PL-604).

``--rebaseline`` (OO and coupling) and ``--reconcile`` (OO) rewrite every row
from the scored source. Given a path that covers only part of the recorded
baseline they used to drop every other row and exit 0, turning the gate off
for those files. They now refuse with exit 2 and write nothing. ``--rebaseline``
also requires a non-blank ``--reason`` and audits every changed metric
(PL-677).
"""

from __future__ import annotations

import json
import os
import subprocess
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.domain.errors import IncompleteScanError
from oo_ratchet.coupling.cli import main as coupling_main
from oo_ratchet.oo.cli import main as oo_main
from oo_ratchet.suppression.cli import main as suppression_main
from tests.oo.test_oo_ratchet import BROKEN, GOOD, WORSE, GitFixture
from tests.programs import program

if TYPE_CHECKING:
    from collections.abc import Callable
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


def _seat(fx: GitFixture, main: Callable[[list[str]], int]) -> str:
    assert main(["pkg", "--rebaseline", "--reason", "seed"]) == 0
    return fx.commit("seed")


def _usage_error(main: Callable[[list[str]], int], argv: list[str]) -> int:
    """Return the exit code of a call that may stop in argparse."""
    try:
        return main(argv)
    except SystemExit as stop:
        return int(stop.code or 0)


class TestPartialSourceRefused:
    """A source that leaves recorded files out refuses; nothing is written."""

    @pytest.mark.parametrize("target", ["pkg/sub", "pkg/a.py"])
    def test_oo_rebaseline(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str], target: str
    ) -> None:
        _seat(fx, oo_main)
        before = (fx.root / OO_STATE).read_text()
        capsys.readouterr()
        code = oo_main([target, "--rebaseline", "--reason", "x"])
        out = capsys.readouterr().out
        assert code == 2, out
        assert "--rebaseline-files PATH --reason TEXT" in out
        assert (fx.root / OO_STATE).read_text() == before

    def test_oo_reconcile(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        fx.set_origin_main(_seat(fx, oo_main))
        before = (fx.root / OO_STATE).read_text()
        capsys.readouterr()
        code = oo_main(["pkg/sub", "--reconcile"])
        out = capsys.readouterr().out
        assert code == 2, out
        assert "pkg/a.py" in out
        assert (fx.root / OO_STATE).read_text() == before

    def test_coupling_rebaseline(
        self, fx: GitFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seat(fx, coupling_main)
        before = (fx.root / COUPLING_STATE).read_text()
        capsys.readouterr()
        code = coupling_main(["pkg/sub", "--rebaseline", "--reason", "x"])
        out = capsys.readouterr().out
        assert code == 2, out
        assert "--rebaseline-files PATH --reason TEXT" in out
        assert (fx.root / COUPLING_STATE).read_text() == before

    def test_deleted_file_row_is_still_dropped(self, fx: GitFixture) -> None:
        """A row whose file is gone from disk is not a coverage gap."""
        _seat(fx, oo_main)
        (fx.root / "pkg/a.py").unlink()
        assert oo_main(["pkg", "--rebaseline", "--reason", "drop a"]) == 0
        assert "pkg/a.py" not in _rows(fx, OO_STATE)
        assert _audit(fx, OO_AUDIT)[-1]["removed"] == ["pkg/a.py"]


class TestReasonRequired:
    """``--rebaseline`` without a non-blank ``--reason`` is a usage error."""

    @pytest.mark.parametrize("main", [oo_main, coupling_main])
    @pytest.mark.parametrize("reason", [[], ["--reason", "  "]])
    def test_refused(
        self,
        fx: GitFixture,
        main: Callable[[list[str]], int],
        reason: list[str],
    ) -> None:
        _seat(fx, main)
        state = OO_STATE if main is oo_main else COUPLING_STATE
        before = (fx.root / state).read_text()
        fx.write("pkg/a.py", WORSE)
        assert _usage_error(main, ["pkg", "--rebaseline", *reason]) == 2
        assert (fx.root / state).read_text() == before


class TestAuditCarriesReasonAndDeltas:
    """The rebaseline audit line names the reason and every changed metric."""

    def test_oo(self, fx: GitFixture) -> None:
        _seat(fx, oo_main)
        fx.write("pkg/a.py", WORSE)
        assert oo_main(["pkg", "--rebaseline", "--reason", "accept a"]) == 0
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
        _seat(fx, coupling_main)
        fx.write("pkg/a.py", "from pkg.sub import b\n" + GOOD)
        assert coupling_main(["pkg", "--rebaseline", "--reason", "accept a"]) == 0
        entry = _audit(fx, COUPLING_AUDIT)[-1]
        assert entry["reason"] == "accept a"
        deltas = entry["deltas"]
        assert isinstance(deltas, dict)
        assert "pkg/a.py" in deltas


class TestUnparseableRowKept:
    """A reset never drops the row of a recorded file that fails to parse."""

    @pytest.mark.usefixtures("capsys")
    @pytest.mark.parametrize("main", [oo_main, coupling_main])
    def test_refused_and_row_kept(
        self,
        fx: GitFixture,
        main: Callable[[list[str]], int],
    ) -> None:
        _seat(fx, main)
        state = OO_STATE if main is oo_main else COUPLING_STATE
        before = (fx.root / state).read_text()
        fx.write("pkg/a.py", BROKEN)
        # The scan is incomplete: the dispatcher turns this into exit 2.
        with pytest.raises(IncompleteScanError, match=r"pkg/a\.py could not be parsed"):
            main(["pkg", "--rebaseline", "--reason", "x"])
        assert (fx.root / state).read_text() == before


class TestBlessReasonRequired:
    """``--rebaseline-files`` without a non-blank ``--reason`` exits 2 too."""

    @pytest.mark.parametrize("main", [oo_main, coupling_main])
    @pytest.mark.parametrize("reason", [[], ["--reason", "  "]])
    def test_refused(
        self,
        fx: GitFixture,
        main: Callable[[list[str]], int],
        reason: list[str],
    ) -> None:
        _seat(fx, main)
        argv = ["pkg", "--rebaseline-files", "pkg/a.py", *reason]
        assert _usage_error(main, argv) == 2


needs_permissions = pytest.mark.skipif(
    os.geteuid() == 0, reason="root reads a mode-000 directory"
)


@needs_permissions
class TestUnreadableDirectoryIsNotDeleted:
    """A directory the scan cannot read fails the gate; no row is dropped."""

    @pytest.mark.usefixtures("capsys")
    @pytest.mark.parametrize("main", [oo_main, coupling_main])
    def test_rebaseline_fails_as_unreadable(
        self,
        fx: GitFixture,
        main: Callable[[list[str]], int],
    ) -> None:
        _seat(fx, main)
        state = OO_STATE if main is oo_main else COUPLING_STATE
        before = (fx.root / state).read_text()
        locked = fx.root / "pkg/sub"
        locked.chmod(0)
        try:
            with pytest.raises(IncompleteScanError, match="Permission denied"):
                main(["pkg", "--rebaseline", "--reason", "again"])
        finally:
            locked.chmod(0o755)
        assert (fx.root / state).read_text() == before

    @pytest.mark.usefixtures("capsys")
    def test_reconcile_fails_as_unreadable(self, fx: GitFixture) -> None:
        fx.set_origin_main(_seat(fx, oo_main))
        before = (fx.root / OO_STATE).read_text()
        locked = fx.root / "pkg/sub"
        locked.chmod(0)
        try:
            with pytest.raises(IncompleteScanError, match="Permission denied"):
                oo_main(["pkg", "--reconcile"])
        finally:
            locked.chmod(0o755)
        assert (fx.root / OO_STATE).read_text() == before


class TestCaseOnlyRename:
    """A file renamed only in case is gone under its old name."""

    def _rename(self, fx: GitFixture) -> None:
        subprocess.run(
            [program("git"), "mv", "pkg/a.py", "pkg/A.py"], cwd=fx.root, check=True
        )

    def test_rebaseline(self, fx: GitFixture) -> None:
        _seat(fx, oo_main)
        self._rename(fx)
        assert oo_main(["pkg", "--rebaseline", "--reason", "rename"]) == 0
        rows = _rows(fx, OO_STATE)
        assert "pkg/A.py" in rows
        assert "pkg/a.py" not in rows

    def test_reconcile(self, fx: GitFixture) -> None:
        fx.set_origin_main(_seat(fx, oo_main))
        self._rename(fx)
        assert oo_main(["pkg", "--reconcile"]) == 0
        assert "pkg/a.py" not in _rows(fx, OO_STATE)


class TestFirstBaselineNeedsNoReason:
    """Creating the first baseline discards nothing, so it needs no reason."""

    @pytest.mark.parametrize("main", [oo_main, coupling_main])
    def test_metric_gates(
        self, fx: GitFixture, main: Callable[[list[str]], int]
    ) -> None:
        assert main(["pkg", "--rebaseline"]) == 0
        audit = OO_AUDIT if main is oo_main else COUPLING_AUDIT
        assert _audit(fx, audit)[-1].get("reason") is None

    def test_suppressions(self, fx: GitFixture) -> None:
        assert suppression_main(["pkg", "--rebaseline"]) == 0
        audit = ".punt-labs/oo-ratchet/suppression-audit.jsonl"
        assert _audit(fx, audit)[-1].get("reason") is None

    @pytest.mark.usefixtures("fx")
    def test_suppressions_later_needs_one(self) -> None:
        assert suppression_main(["pkg", "--rebaseline"]) == 0
        assert _usage_error(suppression_main, ["pkg", "--rebaseline"]) == 2


class TestEmptyPathList:
    """``--rebaseline-files ,`` names no file: a usage error."""

    @pytest.mark.parametrize("main", [oo_main, coupling_main])
    def test_exit_2(self, fx: GitFixture, main: Callable[[list[str]], int]) -> None:
        _seat(fx, main)
        argv = ["pkg", "--rebaseline-files", ",", "--reason", "x"]
        assert _usage_error(main, argv) == 2


def test_the_refusal_names_both_ways_forward(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    _seat(fx, oo_main)
    capsys.readouterr()
    assert oo_main(["pkg/sub", "--rebaseline", "--reason", "x"]) == 2
    out = capsys.readouterr().out
    assert "outside this source" in out
    assert "--check ignores them" in out
    assert "pkg/a.py" in out
