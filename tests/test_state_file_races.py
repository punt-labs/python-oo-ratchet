"""An audit append under a lock, and cleanups that fail (review round 2).

A failed append cuts the log back only to the length it had once this writer
held the lock, so a line another writer added first survives. A cleanup that
fails too (the cut, or removing a temporary file) never lets a raw ``OSError``
escape: it is logged and named in one ``StateWriteError`` whose cause is the
first failure. A retired metric alone makes a file neither gained nor lost.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path
from typing import Any

import pytest

from oo_ratchet.core.adapters.atomicfile import AtomicFile, StateWriteError
from oo_ratchet.core.application.rowchanges import RowChanges
from tests.core.test_capped_gate import policy

OTHER = '{"other": 2}\n'


def _fail_after_another_writer(monkeypatch: pytest.MonkeyPatch, log: Path) -> None:
    """Another process completes its append just after we open the log;
    then our own write fails part-way."""
    real_open, real_write = os.open, os.write

    def opening(path: Any, flags: int, mode: int = 0o777) -> int:
        fd = real_open(path, flags, mode)
        if Path(path) == log:
            with Path(log).open("a", encoding="utf-8") as other:
                other.write(OTHER)
        return fd

    def writing(fd: int, data: bytes) -> int:
        real_write(fd, bytes(data[:3]))
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "open", opening)
    monkeypatch.setattr(os, "write", writing)


@pytest.mark.parametrize("present", [True, False], ids=["existing", "absent"])
def test_another_writers_line_survives_a_failed_append(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, present: bool
) -> None:
    log = tmp_path / "audit.jsonl"
    if present:
        log.write_text('{"mine": 1}\n', encoding="utf-8")
    expected = ('{"mine": 1}\n' if present else "") + OTHER
    _fail_after_another_writer(monkeypatch, log)
    with pytest.raises(StateWriteError, match="No space"):
        AtomicFile(log, "audit log").append('{"new": 3}\n')
    monkeypatch.undo()
    assert log.read_text(encoding="utf-8") == expected


def test_a_failed_cut_is_one_state_error_naming_both(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    log = tmp_path / "audit.jsonl"
    log.write_text('{"a": 1}\n', encoding="utf-8")
    real_write = os.write

    def partial(fd: int, data: bytes) -> int:
        real_write(fd, bytes(data[:3]))
        raise OSError(errno.ENOSPC, "No space left on device")

    def no_cut(_fd: int, _size: int) -> None:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(os, "write", partial)
    monkeypatch.setattr(os, "ftruncate", no_cut)
    with pytest.raises(StateWriteError) as caught:
        AtomicFile(log, "audit log").append('{"b": 2}\n')
    monkeypatch.undo()
    message = str(caught.value)
    assert "No space left on device" in message
    assert "cleanup also failed: Input/output error" in message
    assert isinstance(caught.value.__cause__, OSError)
    assert caught.value.__cause__.errno == errno.ENOSPC
    assert any(r.levelname == "ERROR" for r in caplog.records)


def test_a_failed_temporary_cleanup_is_one_state_error_naming_both(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    path = tmp_path / "baseline.json"
    path.write_text("{}\n", encoding="utf-8")
    before = path.read_bytes()

    def no_sync(_fd: int) -> None:
        raise OSError(errno.EIO, "Input/output error")

    def no_unlink(_self: Path, *, missing_ok: bool = False) -> None:
        assert missing_ok
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(os, "fsync", no_sync)
    monkeypatch.setattr(Path, "unlink", no_unlink)
    with pytest.raises(StateWriteError) as caught:
        AtomicFile(path, "baseline file").write('{"x": 1}\n')
    monkeypatch.undo()
    message = str(caught.value)
    assert "Input/output error" in message
    assert "cleanup also failed: Permission denied" in message
    assert isinstance(caught.value.__cause__, OSError)
    assert caught.value.__cause__.errno == errno.EIO
    assert path.read_bytes() == before
    assert any(r.levelname == "ERROR" for r in caplog.records)


def test_a_retired_metric_alone_is_neither_gained_nor_lost() -> None:
    old = {
        "a.py": {"efferent": 5.0, "retired": 1.0},
        "b.py": {"efferent": 5.0},
    }
    new = {"a.py": {"efferent": 5.0}, "b.py": {"efferent": 7.0}}
    changes = RowChanges(policy(), old, new)
    assert changes.deltas == {
        "a.py": {"retired": [1.0, 0.0]},
        "b.py": {"efferent": [5.0, 7.0]},
    }
    assert (changes.gained, changes.lost) == (0, 1)


def test_a_retired_metric_that_held_zero_is_not_a_change() -> None:
    old = {"a.py": {"efferent": 5.0, "retired": 0.0}}
    new = {"a.py": {"efferent": 5.0}}
    assert RowChanges(policy(), old, new).deltas == {}


def test_a_failed_close_after_a_synced_append_keeps_the_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once the line is synced the append has happened; a failing ``close``
    must not report it as failed, or the caller rolls back a baseline whose
    audit line stays in the trail."""
    log = tmp_path / "audit.jsonl"
    real_close = os.close
    closed: list[int] = []

    def closing(fd: int) -> None:
        closed.append(fd)
        real_close(fd)
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(os, "close", closing)
    AtomicFile(log, "audit log").append('{"new": 3}\n')
    monkeypatch.undo()
    assert closed
    assert log.read_text(encoding="utf-8") == '{"new": 3}\n'
