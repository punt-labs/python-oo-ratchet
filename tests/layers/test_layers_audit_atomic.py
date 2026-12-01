"""The baseline and its audit line land together or not at all (PL-1388)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.adapters import edgefiles

if TYPE_CHECKING:
    from tests.layers_repo import LayersRepo


def _failing_log(error: BaseException) -> object:
    """Return a ``logger.info`` that raises ``error`` once the audit line is out."""
    real = edgefiles.logger.info

    def info(msg: str, *args: object) -> None:
        if msg.startswith("Appended"):
            raise error
        real(msg, *args)

    return info


@pytest.mark.parametrize("error", [RuntimeError("log broke"), KeyboardInterrupt()])
def test_a_failure_after_the_audit_line_is_written_reverts_both(
    repo: LayersRepo, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    repo.adopt()
    repo.edit("kernel", "")
    audit = repo.root / ".punt-labs/oo-ratchet/layers-audit.jsonl"
    before = (repo.baseline.read_text(), audit.read_text())
    monkeypatch.setattr(edgefiles.logger, "info", _failing_log(error))
    with pytest.raises(type(error)):
        repo.run("--update")
    assert (repo.baseline.read_text(), audit.read_text()) == before
