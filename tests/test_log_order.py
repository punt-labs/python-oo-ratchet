"""The ``log`` verbs print the audit history oldest first, whatever the file order."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.layers_repo import LayersRepo

pytestmark = pytest.mark.slow

LATE, EARLY, UNDATED = "2026-03-02T00:00:00Z", "2026-03-01T00:00:00Z", "?"
"""A merge appends one branch's rows after another's, so a file holds LATE first."""

FILES = {
    "oo": "oo-audit.jsonl",
    "coupling": "coupling-audit.jsonl",
    "suppressions": "suppression-audit.jsonl",
}


def _stamps(
    gate: str, rows: list[dict[str, object]], capsys: pytest.CaptureFixture[str]
) -> list[str]:
    audit = Path(".punt-labs/oo-ratchet") / FILES[gate]
    audit.parent.mkdir(parents=True, exist_ok=True)
    audit.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    capsys.readouterr()
    assert main([gate, "log", "src/app"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    return [line.split()[0] for line in lines[2:]]


@pytest.mark.parametrize("gate", sorted(FILES))
def test_log_prints_rows_oldest_first_when_the_file_is_not(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    rows: list[dict[str, object]] = [
        {"ts": LATE, "verdict": "update"},
        {"ts": EARLY, "verdict": "update"},
    ]
    assert _stamps(gate, rows, capsys) == [EARLY, LATE]


@pytest.mark.parametrize("gate", sorted(FILES))
def test_log_keeps_file_order_for_rows_of_one_time_and_puts_undated_rows_first(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    rows: list[dict[str, object]] = [
        {"ts": LATE, "verdict": "update", "commit": "aaaaaaa", "reason": "aaaaaaa"},
        {"ts": LATE, "verdict": "update", "commit": "bbbbbbb", "reason": "bbbbbbb"},
        {"verdict": "update"},
    ]
    audit = Path(".punt-labs/oo-ratchet") / FILES[gate]
    assert _stamps(gate, rows, capsys) == [UNDATED, LATE, LATE]
    assert main([gate, "log", "src/app"]) == 0
    printed = capsys.readouterr().out
    assert 0 < printed.index("aaaaaaa") < printed.index("bbbbbbb")
    out_rows = [json.loads(line) for line in audit.read_text().splitlines()]
    assert out_rows == rows, "the view must not rewrite the append-only file"


@pytest.mark.parametrize("gate", [*sorted(FILES), "layers"])
def test_status_names_the_newest_entry_as_the_last_audit_not_the_last_line(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """``status`` and ``log`` agree: the last audit is the last row ``log`` prints."""
    del repo
    rows: list[dict[str, object]] = [
        {"ts": EARLY, "verdict": "update"},
        {"ts": LATE, "verdict": "relaxed"},
        {"ts": LATE, "verdict": "rebaseline"},
        {"ts": EARLY, "verdict": "update"},
        {"verdict": "update"},
    ]
    name = FILES.get(gate, "layers-audit.jsonl")
    audit = Path(".punt-labs/oo-ratchet") / name
    audit.parent.mkdir(parents=True, exist_ok=True)
    audit.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    capsys.readouterr()
    assert main(["status", "src/app"]) == 0
    line = next(
        row for row in capsys.readouterr().out.splitlines() if row.startswith(gate)
    )
    assert line.endswith("last audit 2026-03-02 rebaseline"), line
