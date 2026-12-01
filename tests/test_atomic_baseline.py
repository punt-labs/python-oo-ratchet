"""A baseline file is replaced whole or not at all, and read failures are state errors.

A save that fails part-way (a full disk, a failed flush, a failed rename) must
leave the previous file byte-identical, so ``AuditedWrite`` never meets a
truncated baseline it cannot roll back. A checkpoint read that fails is the
gate's unreadable state, as every other read of the file is.
"""

from __future__ import annotations

import errno
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from oo_ratchet.core.adapters.jsonstore import AuditFile, JsonBaselineStore
from oo_ratchet.core.adapters.oostore import OoBaselineStore
from oo_ratchet.core.adapters.tallyfiles import JsonTallyStore
from oo_ratchet.core.application.auditedwrite import AuditedWrite
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.tallies import Tally

OLD_ROWS = {"a.py": {"max_complexity": 10.0}}
NEW_ROWS = {"a.py": {"max_complexity": 12.0}, "b.py": {"max_complexity": 1.0}}
OLD_TALLY = Tally({"noqa": 1}, {"a.py": {"noqa": 1}})
NEW_TALLY = Tally({"noqa": 9}, {"a.py": {"noqa": 9}})


def _no_space(*_args: Any, **_kwargs: Any) -> Any:
    raise OSError(errno.ENOSPC, "No space left on device")


def _half_then_no_space(path: Path, data: str, *_args: Any, **_kwargs: Any) -> int:
    with path.open("w") as handle:
        handle.write(data[: len(data) // 2])
    raise OSError(errno.ENOSPC, "No space left on device")


class _FillingHandle:
    """A file handle on a disk that fills half-way through the write."""

    _handle: Any

    def __init__(self, handle: Any) -> None:
        self._handle = handle

    def __enter__(self) -> _FillingHandle:
        return self

    def __exit__(self, *exc: object) -> None:
        self._handle.close()

    def write(self, text: str) -> int:
        self._handle.write(text[: len(text) // 2])
        self._handle.flush()
        raise OSError(errno.ENOSPC, "No space left on device")


def _filling_disk(mp: pytest.MonkeyPatch) -> None:
    """Fail every way a whole-file write can: the direct write and the handle."""
    real = os.fdopen

    def filling(*args: Any, **kwargs: Any) -> _FillingHandle:
        return _FillingHandle(real(*args, **kwargs))

    mp.setattr(Path, "write_text", _half_then_no_space)
    mp.setattr(os, "fdopen", filling)


FAILURES: dict[str, Callable[[pytest.MonkeyPatch], None]] = {
    "write": _filling_disk,
    "fsync": lambda mp: mp.setattr(os, "fsync", _no_space),
    "replace": lambda mp: mp.setattr(os, "replace", _no_space),
}


def _metric_store(kind: str, path: Path) -> JsonBaselineStore:
    return OoBaselineStore(path) if kind == "oo" else JsonBaselineStore(path)


@pytest.mark.parametrize("failure", list(FAILURES))
@pytest.mark.parametrize("kind", ["oo", "coupling"])
def test_a_failed_metric_save_leaves_the_file_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str, kind: str
) -> None:
    path = tmp_path / "state" / "baseline.json"
    _metric_store(kind, path).save(OLD_ROWS)
    before = path.read_bytes()
    FAILURES[failure](monkeypatch)
    with pytest.raises(OSError, match="No space"):
        _metric_store(kind, path).save(NEW_ROWS)
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert sorted(p.name for p in path.parent.iterdir()) == ["baseline.json"]


@pytest.mark.parametrize("failure", list(FAILURES))
def test_a_failed_tally_save_leaves_the_file_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    path = tmp_path / "state" / "suppression-baseline.json"
    JsonTallyStore(path).save(OLD_TALLY)
    before = path.read_bytes()
    store = JsonTallyStore(path)
    FAILURES[failure](monkeypatch)
    with pytest.raises(OSError, match="No space"):
        store.save(NEW_TALLY)
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert store.total() == 1
    assert sorted(p.name for p in path.parent.iterdir()) == [
        "suppression-baseline.json"
    ]


def test_a_failed_save_through_the_audited_write_writes_no_audit_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "baseline.json"
    audit = tmp_path / "audit.jsonl"
    store = OoBaselineStore(path)
    store.save(OLD_ROWS)
    before = path.read_bytes()
    monkeypatch.setattr(Path, "write_text", _half_then_no_space)
    monkeypatch.setattr(os, "replace", _no_space)
    with pytest.raises(OSError, match="No space"):
        AuditedWrite(store, AuditFile(audit)).save(
            NEW_ROWS, AuditRecord(verdict="rebaseline", reason="r")
        )
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert not audit.exists()


def _not_utf8(path: Path) -> None:
    path.write_bytes(b"\xff\xfe{")


def _locked(path: Path) -> None:
    path.write_text("{}")
    path.chmod(0)


READS: dict[str, Callable[[Path], None]] = {"not-utf8": _not_utf8}
if os.geteuid() != 0:
    READS["no-permission"] = _locked


@pytest.mark.parametrize("damage", list(READS))
@pytest.mark.parametrize(
    "store",
    [JsonBaselineStore, OoBaselineStore, JsonTallyStore],
    ids=["coupling", "oo", "suppressions"],
)
def test_an_unreadable_checkpoint_is_unreadable_state(
    tmp_path: Path, damage: str, store: Callable[[Path], Any]
) -> None:
    path = tmp_path / "baseline.json"
    path.write_text("{}")
    opened = store(path)
    READS[damage](path)
    try:
        with pytest.raises(StateError, match="unreadable"):
            opened.checkpoint()
    finally:
        path.chmod(0o644)
