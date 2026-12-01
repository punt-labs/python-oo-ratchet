"""Two writers of one gate's state never undo each other (PR #124 review).

``AuditedWrite`` checkpoints, saves, appends and, on a failed append,
restores. Without a lock spanning those steps, writer A could restore its
checkpoint over writer B's completed write, leaving B's audit line with no
baseline change behind it. The state directory is locked from the checkpoint
to the end, so B waits for A.
"""

from __future__ import annotations

import errno
import os
import sys
import threading
from pathlib import Path

import pytest

from oo_ratchet.core.adapters.jsonstore import AuditFile
from oo_ratchet.core.adapters.oostore import OoBaselineStore
from oo_ratchet.core.application.auditedwrite import AuditedWrite
from oo_ratchet.core.domain.records import AuditRecord

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="flock is POSIX")

FIRST = {"a.py": {"max_complexity": 1.0}}
FROM_A = {"a.py": {"max_complexity": 2.0}}
FROM_B = {"a.py": {"max_complexity": 3.0}}


class _SlowFailingAudit(AuditFile):
    """Writer A's audit: it signals that A has saved, waits, then fails."""

    _saved: threading.Event
    _b_done: threading.Event

    def arm(self, saved: threading.Event, b_done: threading.Event) -> None:
        self._saved = saved
        self._b_done = b_done

    def append(self, record: AuditRecord) -> None:
        self._saved.set()
        self._b_done.wait(timeout=1.0)
        raise OSError(errno.ENOSPC, "No space left on device")


def _state(tmp_path: Path) -> tuple[Path, Path]:
    state = tmp_path / "state"
    baseline, audit = state / "oo-baseline.json", state / "oo-audit.jsonl"
    AuditedWrite(OoBaselineStore(baseline), AuditFile(audit)).save(
        FIRST, AuditRecord(verdict="rebaseline", reason="seed")
    )
    return baseline, audit


def test_a_failed_append_never_undoes_another_writers_change(tmp_path: Path) -> None:
    baseline, audit_path = _state(tmp_path)
    saved, b_done = threading.Event(), threading.Event()
    slow = _SlowFailingAudit(audit_path)
    slow.arm(saved, b_done)

    def writer_b() -> None:
        saved.wait(timeout=5)
        AuditedWrite(OoBaselineStore(baseline), AuditFile(audit_path)).save(
            FROM_B, AuditRecord(verdict="rebaseline", reason="b")
        )
        b_done.set()

    b = threading.Thread(target=writer_b)
    b.start()
    with pytest.raises(OSError, match="No space"):
        AuditedWrite(OoBaselineStore(baseline), slow).save(
            FROM_A, AuditRecord(verdict="rebaseline", reason="a")
        )
    b.join(timeout=10)
    assert not b.is_alive()
    assert OoBaselineStore(baseline).rows() == FROM_B
    reasons = [r.reason for r in AuditFile(audit_path).records()]
    assert reasons == ["seed", "b"]


def test_a_held_lock_makes_a_second_write_wait(tmp_path: Path) -> None:
    import fcntl

    baseline, audit_path = _state(tmp_path)
    fd = os.open(baseline.parent, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    writer = threading.Thread(
        target=lambda: AuditedWrite(
            OoBaselineStore(baseline), AuditFile(audit_path)
        ).save(FROM_B, AuditRecord(verdict="rebaseline", reason="b"))
    )
    try:
        writer.start()
        writer.join(timeout=0.5)
        assert writer.is_alive()
        assert OoBaselineStore(baseline).rows() == FIRST
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    writer.join(timeout=10)
    assert not writer.is_alive()
    assert OoBaselineStore(baseline).rows() == FROM_B


def test_the_first_write_creates_and_locks_the_state_directory(tmp_path: Path) -> None:
    baseline = tmp_path / "absent" / "state" / "oo-baseline.json"
    audit = baseline.parent / "oo-audit.jsonl"
    AuditedWrite(OoBaselineStore(baseline), AuditFile(audit)).save(
        FIRST, AuditRecord(verdict="rebaseline")
    )
    assert OoBaselineStore(baseline).rows() == FIRST
    assert sorted(p.name for p in baseline.parent.iterdir()) == [
        "oo-audit.jsonl",
        "oo-baseline.json",
    ]


def test_a_lock_that_cannot_be_taken_is_a_state_write_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl

    from oo_ratchet.core.adapters.atomicfile import StateWriteError

    baseline, audit_path = _state(tmp_path)
    before = baseline.read_bytes()

    def no_lock(_fd: int, _op: int) -> None:
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(fcntl, "flock", no_lock)
    with pytest.raises(StateWriteError, match="cannot write baseline file"):
        AuditedWrite(OoBaselineStore(baseline), AuditFile(audit_path)).save(
            FROM_B, AuditRecord(verdict="rebaseline", reason="b")
        )
    monkeypatch.undo()
    assert baseline.read_bytes() == before


def test_on_windows_the_lock_never_opens_the_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows cannot ``os.open`` a directory; the lock there is a no-op."""
    from oo_ratchet.core.adapters import atomicfile

    opened: list[str] = []
    real_open = os.open

    def opening(path: str, flags: int, mode: int = 0o777) -> int:
        if Path(path).is_dir():
            opened.append(path)
            raise PermissionError(errno.EACCES, "Permission denied")
        return real_open(path, flags, mode)

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(os, "open", opening)
    state = tmp_path / "state" / "baseline.json"
    ran = False
    with atomicfile.AtomicFile(state, "baseline").locked():
        ran = True
    monkeypatch.undo()
    assert ran
    assert opened == []
    assert state.parent.is_dir()


def test_on_windows_an_append_never_calls_flock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows has no ``fcntl``; the audit append there must not reach it."""
    import fcntl

    from oo_ratchet.core.adapters.atomicfile import AtomicFile

    def flocking(fd: int, operation: int) -> None:
        raise AssertionError("flock called on win32")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(fcntl, "flock", flocking)
    log = tmp_path / "audit.jsonl"
    AtomicFile(log, "audit log").append('{"a": 1}\n')
    monkeypatch.undo()
    assert log.read_text(encoding="utf-8") == '{"a": 1}\n'
