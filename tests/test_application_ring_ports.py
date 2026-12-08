"""The design and layers application modules depend on ports, not adapters."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main as dispatch

if TYPE_CHECKING:
    import pytest

ROOT = Path(__file__).resolve().parent.parent
APPLICATION = (
    "design/scan.py",
    "design/shadow.py",
    "design/shadow_scan.py",
    "layers/scan.py",
)


class TestApplicationRingPorts:
    """``design`` over this repository reports no outward import by them."""

    def test_no_layer_import_findings_for_design_and_layers_scans(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(ROOT)
        dispatch(["design", "list", "src/oo_ratchet/", "--json"])
        findings = json.loads(capsys.readouterr().out)["findings"]
        hits = [
            f"{f['path']}:{f['line']} {f['detail']}"
            for f in findings
            if f["rule"] == "layer-import" and f["path"].endswith(APPLICATION)
        ]
        assert hits == []
