"""A state file holding an integer past Python's digit limit fails closed.

``json.loads`` raises a plain ``ValueError`` (not ``JSONDecodeError``) for an
integer of more than 4300 digits. Every state-file decoder turns it into the
``StateError`` it raises for any other unreadable file, so a gate exits 2 with
the file named instead of crashing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.adapters.auditview import AuditView
from oo_ratchet.core.adapters.edgeformats import EdgeFormat
from oo_ratchet.core.adapters.formats import AuditFormat, BaselineFormat
from oo_ratchet.core.adapters.jsonstore import AuditFile
from oo_ratchet.core.adapters.tallyformats import LedgerFormat, TallyFormat
from oo_ratchet.core.domain.errors import StateError

if TYPE_CHECKING:
    from pathlib import Path

HUGE = "1" * 5000


def test_the_oo_baseline_refuses_a_huge_integer() -> None:
    text = '{"a.py": {"module_size": ' + HUGE + "}}"
    with pytest.raises(StateError, match=r"unreadable baseline b\.json: Exceeds"):
        BaselineFormat.decode(text, "b.json")


def test_the_oo_audit_refuses_a_huge_integer() -> None:
    with pytest.raises(StateError, match=r"malformed audit entry .*Exceeds"):
        AuditFormat.decode('{"files_scored": ' + HUGE + "}\n")


def test_the_suppression_baseline_refuses_a_huge_integer() -> None:
    match = r"unreadable suppression baseline file s\.json: Exceeds"
    with pytest.raises(StateError, match=match):
        TallyFormat.decode('{"total": ' + HUGE + "}", "s.json")


def test_the_relax_ledger_refuses_a_huge_integer() -> None:
    text = '[{"file": "a.py", "ceiling": ' + HUGE + "}]"
    match = r"unreadable suppression relax ledger r\.json: Exceeds"
    with pytest.raises(StateError, match=match):
        LedgerFormat.decode(text, "r.json")


def test_the_layers_baseline_refuses_a_huge_integer() -> None:
    with pytest.raises(
        StateError, match=r"unreadable layers baseline l\.json: Exceeds"
    ):
        EdgeFormat.decode('{"a": [' + HUGE + "]}", "l.json")


def test_the_audit_log_view_refuses_a_huge_integer(tmp_path: Path) -> None:
    log = tmp_path / "a.jsonl"
    log.write_text('{"ts": ' + HUGE + "}\n")
    with pytest.raises(StateError, match=r"corrupt oo audit log .*Exceeds"):
        AuditView(log, "oo").lines()


def test_a_gate_audit_error_names_the_audit_file(tmp_path: Path) -> None:
    """oo log and the ratchet read the audit through AuditFile; name the file."""
    audit = tmp_path / "oo-audit.jsonl"
    audit.write_text('{"files_scored": ' + HUGE + "}\n")
    with pytest.raises(StateError, match=r"oo-audit\.jsonl: malformed audit entry"):
        AuditFile(audit).records()
