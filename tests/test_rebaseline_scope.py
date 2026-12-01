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
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.coupling.cli import main as coupling_main
from oo_ratchet.oo.cli import main as oo_main
from tests.oo.test_oo_ratchet import BROKEN, GOOD, WORSE, GitFixture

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

    @pytest.mark.parametrize("main", [oo_main, coupling_main])
    def test_refused_and_row_kept(
        self,
        fx: GitFixture,
        capsys: pytest.CaptureFixture[str],
        main: Callable[[list[str]], int],
    ) -> None:
        _seat(fx, main)
        state = OO_STATE if main is oo_main else COUPLING_STATE
        before = (fx.root / state).read_text()
        fx.write("pkg/a.py", BROKEN)
        capsys.readouterr()
        code = main(["pkg", "--rebaseline", "--reason", "x"])
        out = capsys.readouterr().out
        assert code == 1, out
        assert "pkg/a.py" in out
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
