"""This repository's own layers gate: the committed table and baseline agree."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.domain.layer_table import LayerTable

if TYPE_CHECKING:
    import pytest

ROOT = Path(__file__).resolve().parent.parent


class TestOwnLayers:
    """``layers --check`` over ``src/oo_ratchet`` passes the committed baseline."""

    def test_own_source_passes_the_committed_baseline(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(ROOT)
        # HEAD as the base keeps the test independent of whether origin/main
        # is fetched: it compares the committed baseline with the source.
        code = dispatch(["layers", "src/oo_ratchet/", "--check", "--base-ref", "HEAD"])
        out = capsys.readouterr().out
        assert (code, "PASS" in out) == (0, True), out


class TestNoCatchAllRing:
    """Every module is assigned a ring by name; no glob claims unseen modules."""

    PROBES = (
        "oo_ratchet.zz_probe",
        "oo_ratchet.design.zz_probe",
        "oo_ratchet.layers.zz_probe",
        "oo_ratchet.coupling.zz_probe",
        "oo_ratchet.oo.zz_probe",
        "oo_ratchet.suppression.zz_probe",
        "oo_ratchet.core.zz_probe",
    )

    def test_no_ring_glob_claims_a_module_nobody_assigned(self) -> None:
        table = LayerTable.from_text(
            (ROOT / "pyproject.toml").read_text(encoding="utf-8"), "pyproject.toml"
        )
        config = table.config()
        assert config is not None
        claimed = {probe: config.layer(probe) for probe in self.PROBES}
        assert claimed == dict.fromkeys(self.PROBES), claimed

    def test_design_scan_reports_no_unlayered_module(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(ROOT)
        dispatch(["design", "src/oo_ratchet/", "--json"])
        counts = json.loads(capsys.readouterr().out)["counts"]
        assert counts["unlayered-module"] == 0, counts
