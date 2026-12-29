"""State files and audit logs stay consistent when a write fails (review round 1).

Each test drives the real JSON stores and audit files: a failed audit append
leaves the baseline or ledger byte-identical and the audit log as it was, a
replaced file keeps its mode, a CRLF file restores exactly, a read-only state
directory is a clean gate failure, and a retired metric never crashes a reset.
"""

from __future__ import annotations

import errno
import os
import stat
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main as oo_main
from oo_ratchet.core.adapters.atomicfile import AtomicFile
from oo_ratchet.core.adapters.jsonstore import AuditFile
from oo_ratchet.core.adapters.oostore import OoBaselineStore
from oo_ratchet.core.adapters.tallyfiles import (
    JsonLedger,
    JsonTallyStore,
    TallyAuditFile,
)
from oo_ratchet.core.application.auditedwrite import AuditedWrite
from oo_ratchet.core.application.tallyops import (
    TallyOperation,
)
from oo_ratchet.core.application.tallyports import TallyPorts
from oo_ratchet.core.application.waive import Waive
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.tallies import Tally, TallyRecord
from tests.core.doubles import World
from tests.core.test_capped_gate import policy
from tests.core.test_tally import BASE, FakeHistory
from tests.oo.test_oo_ratchet import GOOD, GitFixture

ROOT_READS_ANYTHING = pytest.mark.skipif(
    os.geteuid() == 0, reason="root writes into a read-only directory"
)


def _tally(count: int) -> Tally:
    return Tally({"noqa": count}, {"a.py": {"noqa": count}})


class _RaisingAudit:
    def append(self, _record: TallyRecord) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")


@pytest.fixture
def tally_files(tmp_path: Path) -> Iterator[tuple[Path, Path]]:
    baseline = tmp_path / "state" / "suppression-baseline.json"
    ledger = tmp_path / "state" / "suppression-relax.json"
    yield baseline, ledger


def _ports(baseline: Path, ledger: Path, audit: object) -> TallyPorts:
    history = FakeHistory()
    history.tallies[BASE] = _tally(1)
    return TallyPorts(history, JsonTallyStore(baseline), JsonLedger(ledger), audit)  # type: ignore[arg-type]


class TestSuppressionWritesAreAudited:
    """A failed audit append leaves the suppression files byte-identical."""

    def test_update(self, tally_files: tuple[Path, Path]) -> None:
        baseline, ledger = tally_files
        JsonTallyStore(baseline).save(_tally(5))
        before = baseline.read_bytes()
        with pytest.raises(OSError, match="No space"):
            TallyOperation(_ports(baseline, ledger, _RaisingAudit())).update(
                _tally(1), base_ref=None, require_base=False
            )
        assert baseline.read_bytes() == before

    def test_rebaseline_reloads_the_cached_counts(
        self, tally_files: tuple[Path, Path]
    ) -> None:
        baseline, ledger = tally_files
        JsonTallyStore(baseline).save(_tally(1))
        before = baseline.read_bytes()
        ports = _ports(baseline, ledger, _RaisingAudit())
        with pytest.raises(OSError, match="No space"):
            TallyOperation(ports).rebaseline(_tally(9), reason="grow", source=None)
        assert baseline.read_bytes() == before
        assert ports.store.total() == 1

    def test_relax(self, tally_files: tuple[Path, Path]) -> None:
        baseline, ledger = tally_files
        _ports(baseline, ledger, _RaisingAudit())
        JsonLedger(ledger).save(JsonLedger(ledger).with_ceiling("b.py", 4, "old"))
        before = ledger.read_bytes()
        ports = _ports(baseline, ledger, _RaisingAudit())
        with pytest.raises(OSError, match="No space"):
            TallyOperation(ports).relax(
                _tally(3), target="pkg", base_ref=None, file="a.py", justify="why"
            )
        assert ledger.read_bytes() == before
        assert ports.ledger.ledger().ceiling("a.py") is None


ROWS = {"a.py": {"max_complexity": 1.0}}


def _fail_second_fsync(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the audit append's fsync (the second call) fails."""
    real = os.fsync
    calls = {"n": 0}

    def fsync(fd: int) -> None:
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError(errno.EIO, "Input/output error")
        real(fd)

    monkeypatch.setattr(os, "fsync", fsync)


def _torn_write(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every ``os.write`` writes half its bytes, then the file is too large."""
    real = os.write

    def write(fd: int, data: bytes) -> int:
        real(fd, data[: max(1, len(data) // 2)])
        raise OSError(errno.EFBIG, "File too large")

    monkeypatch.setattr(os, "write", write)


FAILED_APPENDS: dict[str, Callable[[pytest.MonkeyPatch], None]] = {
    "full-line-then-raise": _fail_second_fsync,
    "torn-line": _torn_write,
}


@pytest.mark.parametrize("failure", list(FAILED_APPENDS))
def test_a_failed_append_leaves_baseline_and_audit_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    store = OoBaselineStore(tmp_path / "oo-baseline.json")
    audit = AuditFile(tmp_path / "oo-audit.jsonl")
    AuditedWrite(store, audit).save(ROWS, AuditRecord(verdict="rebaseline"))
    baseline_before = store.path.read_bytes()
    audit_before = audit.path.read_bytes()
    if failure == "torn-line":
        # The baseline write is atomic; tear only the audit append.
        store.save({"a.py": {"max_complexity": 2.0}})
        store.save(ROWS)
    FAILED_APPENDS[failure](monkeypatch)
    with pytest.raises(OSError):
        AuditedWrite(store, audit).save(
            {"a.py": {"max_complexity": 9.0}}, AuditRecord(verdict="relaxed")
        )
    monkeypatch.undo()
    assert store.path.read_bytes() == baseline_before
    assert audit.path.read_bytes() == audit_before
    assert len(audit.records()) == 1


@pytest.mark.parametrize("failure", list(FAILED_APPENDS))
def test_a_failed_suppression_append_leaves_the_audit_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    audit = TallyAuditFile(tmp_path / "suppression-audit.jsonl")
    audit.append(TallyRecord("update", 1))
    before = (tmp_path / "suppression-audit.jsonl").read_bytes()
    if failure == "full-line-then-raise":
        monkeypatch.setattr(os, "fsync", _raise_eio)
    else:
        FAILED_APPENDS[failure](monkeypatch)
    with pytest.raises(OSError):
        audit.append(TallyRecord("update", 2))
    monkeypatch.undo()
    assert (tmp_path / "suppression-audit.jsonl").read_bytes() == before


def _raise_eio(_fd: int) -> None:
    raise OSError(errno.EIO, "Input/output error")


class TestFileMode:
    """A replaced file keeps its mode; a new one gets the umask's default."""

    def test_existing_mode_is_kept(self, tmp_path: Path) -> None:
        path = tmp_path / "baseline.json"
        path.write_text("{}\n")
        path.chmod(0o640)
        AtomicFile(path, "baseline file").write('{"a": 1}\n')
        assert stat.S_IMODE(path.stat().st_mode) == 0o640

    def test_new_file_follows_the_umask(self, tmp_path: Path) -> None:
        mask = os.umask(0o022)
        try:
            path = tmp_path / "baseline.json"
            AtomicFile(path, "baseline file").write("{}\n")
            assert stat.S_IMODE(path.stat().st_mode) == 0o644
        finally:
            os.umask(mask)

    def test_reading_the_umask_never_opens_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No moment of the write leaves the process creating open files."""
        real = os.umask
        seen: list[int] = []

        def recording(mask: int) -> int:
            seen.append(mask)
            return real(mask)

        mask = real(0o022)
        monkeypatch.setattr(os, "umask", recording)
        try:
            AtomicFile(tmp_path / "baseline.json", "baseline file").write("{}\n")
        finally:
            real(mask)
        assert seen == [0o777, 0o022]


def test_a_crlf_file_restores_byte_identical(tmp_path: Path) -> None:
    path = tmp_path / "baseline.json"
    path.write_bytes(b'{\r\n  "a.py": {}\r\n}\r\n')
    before = path.read_bytes()
    store = OoBaselineStore(path)
    checkpoint = store.checkpoint()
    store.save({})
    store.restore(checkpoint)
    assert path.read_bytes() == before


@ROOT_READS_ANYTHING
def test_a_read_only_state_directory_is_a_clean_gate_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    fx = GitFixture(tmp_path / "work")
    fx.write("pkg/__init__.py", "")
    fx.write("pkg/a.py", GOOD)
    assert oo_main(["oo", "rebaseline", "pkg", "--reason", "seed"]) == 0
    state = fx.root / ".punt-labs/oo-ratchet"
    state.chmod(0o555)
    capsys.readouterr()
    try:
        code = oo_main(["oo", "rebaseline", "pkg", "--reason", "x"])
    finally:
        state.chmod(0o755)
    out = capsys.readouterr().out
    assert code == 1, out
    assert "cannot write baseline file" in out


def test_a_retired_metric_in_the_baseline_does_not_crash_a_reset() -> None:
    w = World()
    w.source.scores = {"a.py": {"efferent": 8.0}}
    w.store.data = {"a.py": {"efferent": 8.0, "retired": 3.0}}
    verdict = Waive(*w.args(policy())).rebaseline(reason="r", source=None)
    assert verdict.passed
    record = w.audit.log[-1]
    assert record.deltas == {"a.py": {"retired": [3.0, 0.0]}}
    assert (record.files_improved, record.files_regressed) == (0, 0)
