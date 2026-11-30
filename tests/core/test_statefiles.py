"""`StateMigration` can say which legacy root files exist without moving them."""

from __future__ import annotations

from pathlib import Path

from oo_ratchet.core.adapters.statefiles import StateMigration


def test_legacy_files_lists_what_is_present_and_moves_nothing(tmp_path: Path) -> None:
    (tmp_path / ".oo-baseline.json").write_text("{}")
    (tmp_path / ".suppression-relax.json").write_text("[]")
    found = StateMigration(tmp_path).legacy_files()
    assert [f.legacy for f in found] == [".oo-baseline.json", ".suppression-relax.json"]
    assert (tmp_path / ".oo-baseline.json").exists()
    assert not (tmp_path / ".punt-labs").exists()


def test_legacy_files_is_empty_for_a_repository_with_none(tmp_path: Path) -> None:
    assert StateMigration(tmp_path).legacy_files() == []
