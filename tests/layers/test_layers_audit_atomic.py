"""The baseline and its audit line land together or not at all (PL-1388)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.core.adapters import edgefiles

if TYPE_CHECKING:
    import pytest

    from tests.layers_repo import LayersRepo


def _failing_log(error: BaseException) -> object:
    """Return a ``logger.info`` that raises ``error`` once the audit line is out."""
    real = edgefiles.logger.info

    def info(msg: str, *args: object) -> None:
        if msg.startswith("Appended"):
            raise error
        real(msg, *args)

    return info


def _files(repo: LayersRepo) -> tuple[str, str]:
    audit = repo.root / ".punt-labs/oo-ratchet/layers-audit.jsonl"
    return repo.baseline.read_text(), audit.read_text()


def test_a_failure_after_the_audit_line_is_written_reverts_both(
    repo: LayersRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A crash is no verdict (exit 2, no output), and neither file keeps the write."""
    repo.adopt()
    repo.edit("kernel", "")
    before = _files(repo)
    monkeypatch.setattr(edgefiles.logger, "info", _failing_log(RuntimeError("log")))
    assert repo.run("update") == (2, "")
    assert _files(repo) == before


def test_an_interrupt_after_the_audit_line_exits_130_and_reverts_both(
    repo: LayersRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo.adopt()
    repo.edit("kernel", "")
    before = _files(repo)
    monkeypatch.setattr(edgefiles.logger, "info", _failing_log(KeyboardInterrupt()))
    assert repo.run("update")[0] == 130
    assert _files(repo) == before
