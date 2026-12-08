"""`oo-ratchet status`: each gate's baseline and last audit entry, and the goal."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main
from tests.programs import program

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

GOAL = """
[tool.oo-ratchet.layers]
entry = ["pkg", "pkg.core"]

[tool.oo-ratchet.goal.layers]
mode = "enforce"
allow = 0

[tool.oo-ratchet.goal.oo]
mode = "advise"
allow = 1000
"""


def _project(root: Path, *, goal: bool = True) -> Path:
    """Make a package under ``root`` with a pyproject; return the package dir."""
    package = root / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "core.py").write_text("from __future__ import annotations\n")
    text = '[project]\nname = "pkg"\nversion = "0.1.0"\n' + (GOAL if goal else "")
    (root / "pyproject.toml").write_text(text)
    subprocess.run([program("git"), "init", "-q", str(root)], check=True)
    return package


def _state(root: Path, name: str, text: str) -> None:
    folder = root / ".punt-labs" / "oo-ratchet"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)


def _audit(*entries: dict[str, object]) -> str:
    return "".join(json.dumps(e) + "\n" for e in entries)


def _full_state(root: Path) -> None:
    rows = {"src/pkg/__init__.py": {"module_size": 0.0}, "src/pkg/core.py": {}}
    _state(root, "oo-baseline.json", json.dumps(rows))
    _state(
        root,
        "oo-audit.jsonl",
        _audit(
            {"ts": "2026-12-01T01:00:00Z", "verdict": "pass"},
            {"ts": "2026-12-08T02:00:00Z", "verdict": "rebaseline-files"},
        ),
    )
    _state(root, "coupling-baseline.json", json.dumps({"src/pkg/core.py": {}}))
    _state(root, "suppression-baseline.json", json.dumps({"total": 3}))
    _state(root, "suppression-audit.jsonl", _audit({"ts": "2026-12-02T00:00:00Z"}))
    _state(root, "layers-baseline.json", json.dumps({"pkg.core": ["pkg.cli", "x"]}))


def test_text_lists_each_gate_and_the_goal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _full_state(tmp_path)
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "oo           baseline 2 rows     last audit 2026-12-08 rebaseline-files",
        "coupling     baseline 1 rows     last audit none",
        "suppressions baseline total 3    last audit 2026-12-02 update",
        "layers       baseline 2 edges    last audit none",
        "goal         2 checks, 2 met",
    ]


def test_json_is_one_object_with_every_gate_and_the_goal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _full_state(tmp_path)
    assert main(["status", str(package), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["gates"]["oo"] == {
        "baseline": 2,
        "unit": "rows",
        "last_audit": {"ts": "2026-12-08T02:00:00Z", "action": "rebaseline-files"},
    }
    assert report["gates"]["coupling"]["last_audit"] is None
    assert report["gates"]["suppressions"]["baseline"] == 3
    assert report["gates"]["layers"] == {
        "baseline": 2,
        "unit": "edges",
        "last_audit": None,
    }
    assert report["goal"] == {"checks": 2, "met": 2}


def test_a_missing_baseline_is_none_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path, goal=False)
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "oo           baseline none       last audit none"
    assert lines[-1] == "goal         none declared"


def test_status_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    assert main(["status", str(package), "--json"]) == 0
    capsys.readouterr()
    assert not (tmp_path / ".punt-labs").exists()


def test_a_corrupt_baseline_fails_closed_with_exit_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "oo-baseline.json", "{not json")
    assert main(["status", str(package), "--json"]) == 2
    captured = capsys.readouterr()
    assert "oo-baseline.json" in json.loads(captured.out)["error"]
    assert "oo-baseline.json" in captured.err


def test_a_corrupt_audit_line_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "oo-audit.jsonl", '{"ts": "x", "verdict": "pass"}\n{broken\n')
    assert main(["status", str(package)]) == 2
    assert "oo-audit.jsonl" in capsys.readouterr().err


def test_a_suppression_baseline_without_a_total_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "suppression-baseline.json", json.dumps({"by_file": {}}))
    assert main(["status", str(package)]) == 2
    assert "suppression-baseline.json" in capsys.readouterr().err


def test_an_invalid_goal_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path, goal=False)
    with (tmp_path / "pyproject.toml").open("a") as handle:
        handle.write('\n[tool.oo-ratchet.goal.oo]\nmode = "sometimes"\n')
    assert main(["status", str(package)]) == 2
    assert "error" in capsys.readouterr().err
