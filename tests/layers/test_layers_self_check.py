"""This repository's own layers gate: the committed table and baseline agree."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.domain.layer_table import LayerTable

if TYPE_CHECKING:
    import pytest

ROOT = Path(__file__).resolve().parents[2]


class TestOwnLayers:
    """``layers --check`` over ``src/oo_ratchet`` passes the committed baseline."""

    def test_own_source_passes_the_committed_baseline(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(ROOT)
        # HEAD as the base keeps the test independent of whether origin/main
        # is fetched: it compares the committed baseline with the source.
        code = dispatch(["layers", "check", "src/oo_ratchet/", "--base-ref", "HEAD"])
        out = capsys.readouterr().out
        assert (code, "PASS" in out) == (0, True), out


class TestNoCatchAllRing:
    """Every module is assigned a ring by name; no glob claims unseen modules."""

    PROBES = (
        "oo_ratchet.zz_probe",
        "oo_ratchet.newpkg.zz_probe",
        "oo_ratchet.core.zz_probe",
    )

    def test_no_ring_glob_claims_a_module_nobody_assigned(self) -> None:
        table = LayerTable.from_text(
            LayerTable.Text(
                (ROOT / "pyproject.toml").read_text(encoding="utf-8"), "pyproject.toml"
            )
        )
        config = table.config()
        assert config is not None
        claimed = {probe: config.layer(probe) for probe in self.PROBES}
        assert claimed == dict.fromkeys(self.PROBES), claimed

    def test_design_scan_reports_no_unlayered_module(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(ROOT)
        dispatch(["design", "list", "src/oo_ratchet/", "--json"])
        counts = json.loads(capsys.readouterr().out)["counts"]
        assert counts["unlayered-module"] == 0, counts


class TestTableAloneCoversEveryModule:
    """Dropping ``oo_ratchet.*`` from domain moves no module of the package."""

    @staticmethod
    def _modules() -> list[str]:
        names: list[str] = []
        for path in sorted((ROOT / "src" / "oo_ratchet").rglob("*.py")):
            parts = list(path.with_suffix("").relative_to(ROOT / "src").parts)
            if parts[-1] == "__init__":
                parts.pop()
            names.append(".".join(parts))
        return names

    def test_the_table_alone_assigns_every_module_a_ring(self) -> None:
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        new = LayerTable.from_text(LayerTable.Text(text, "pyproject.toml")).config()
        old_text = text.replace(
            '  "oo_ratchet.suppression.*",\n]',
            '  "oo_ratchet.suppression.*",\n  "oo_ratchet.*",\n]',
        )
        assert old_text != text
        old = LayerTable.from_text(LayerTable.Text(old_text, "pyproject.toml")).config()
        assert new is not None and old is not None
        modules = self._modules()
        assert len(modules) > 150
        changed = {
            m: (old.layer(m), new.layer(m))
            for m in modules
            if old.layer(m) != new.layer(m)
        }
        assert changed == {}, changed
        assert all(new.layer(m) is not None for m in modules)


class TestArgparseModulesAreEntry:
    """Modules that build or print command-line flags are entry, not adapters."""

    MODULES = ("oo_ratchet.design.output", "oo_ratchet.gate_options")

    def test_the_committed_table_puts_them_in_entry(self) -> None:
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        config = LayerTable.from_text(LayerTable.Text(text, "pyproject.toml")).config()
        assert config is not None
        assert {m: config.layer(m) for m in self.MODULES} == dict.fromkeys(
            self.MODULES, "entry"
        )

    def test_suggest_reports_no_conflict_for_them(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(ROOT)
        dispatch(["layers", "suggest", "src/oo_ratchet/"])
        conflicts = [
            line
            for line in capsys.readouterr().out.splitlines()
            if "CONFLICT (" in line
        ]
        assert conflicts == [], conflicts
