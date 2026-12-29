"""`oo-ratchet status`: each gate's baseline and last audit entry, and the goal."""

from __future__ import annotations

import json
import os
import signal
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
        "enabled      off (not enabled)",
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
        "legacy": [],
    }
    assert report["gates"]["coupling"]["last_audit"] is None
    assert report["gates"]["suppressions"]["baseline"] == 3
    assert report["gates"]["layers"] == {
        "baseline": 2,
        "unit": "edges",
        "last_audit": None,
        "legacy": [],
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


def test_a_suppression_baseline_without_a_total_reads_as_zero_like_the_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "suppression-baseline.json", json.dumps({"by_file": {}}))
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2].startswith("suppressions baseline total 0 ")


def test_a_non_object_suppression_baseline_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "suppression-baseline.json", "[1, 2]")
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


def _refused(
    package: Path, capsys: pytest.CaptureFixture[str], *args: str
) -> tuple[int, str]:
    """Run status on ``package`` and return its exit code and stderr."""
    code = main(["status", str(package), *args])
    return code, capsys.readouterr().err


def test_a_missing_source_is_refused_as_goal_show_refuses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    _project(tmp_path)
    _full_state(tmp_path)
    missing = tmp_path / "nope"
    code, err = _refused(missing, capsys)
    assert code == 2
    assert f"Not found: {missing}" in err


def test_a_file_source_is_refused_as_not_a_package_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    code, err = _refused(package / "__init__.py", capsys)
    assert code == 2
    assert "Not a package directory" in err
    assert "cannot be inspected" not in err


def test_a_null_baseline_is_broken_not_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "oo-baseline.json", "null")
    code, err = _refused(package, capsys)
    assert code == 2
    assert "oo-baseline.json" in err


def test_an_unreadable_state_directory_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _full_state(tmp_path)
    folder = tmp_path / ".punt-labs" / "oo-ratchet"
    folder.chmod(0)
    try:
        code, err = _refused(package, capsys)
    finally:
        folder.chmod(0o755)
    assert code == 2
    assert "oo-baseline.json" in err


def test_a_baseline_the_oo_gate_rejects_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "coupling-baseline.json", json.dumps({"a.py": "garbage"}))
    code, err = _refused(package, capsys)
    assert code == 2
    assert "coupling-baseline.json" in err


def test_a_float_suppression_total_reads_as_the_gate_reads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "suppression-baseline.json", json.dumps({"total": 3.0}))
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2].startswith("suppressions baseline total 3 ")


def test_an_audit_log_reads_as_the_gate_reads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    entries = '{"ts": "2026-12-01T00:00:00Z", "verdict": "pass"}\n   \n'
    last = '{"ts": "2026-12-03T00:00:00Z", "verdict": null}\n  \n'
    _state(tmp_path, "oo-audit.jsonl", entries + last)
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].endswith("last audit 2026-12-03 update")


def test_a_suppressions_audit_line_the_log_reads_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The suppressions gate never decodes its audit; its ``log`` takes any object.

    A ``commit`` that is not a string, or an entry with no ``ts``, is shown,
    not refused, as ``suppressions log`` shows it. An entry with no ``ts``
    counts as the oldest, so a dated entry is the last audit whatever its line.
    """
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(
        tmp_path,
        "suppression-audit.jsonl",
        _audit({"ts": "2026-12-01T00:00:00Z", "commit": 5}, {"total": 3}),
    )
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2].endswith("last audit 2026-12-01 update")
    _state(tmp_path, "suppression-audit.jsonl", _audit({"total": 3}))
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2].endswith("last audit ? update")


def test_an_oo_audit_entry_with_no_ts_is_shown_as_the_gate_accepts_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "oo-audit.jsonl", _audit({"verdict": "pass"}))
    assert main(["--json", "status", str(package)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["gates"]["oo"]["last_audit"] == {"ts": None, "action": "pass"}


NAMESPACE = """
[tool.oo-ratchet]
namespace = "ns"
roots = ["a/ns", "b/ns"]

[tool.oo-ratchet.layers]
entry = ["ns.x", "ns.y"]

[tool.oo-ratchet.goal.layers]
mode = "enforce"
allow = 0
"""


def test_status_joins_the_portions_of_a_namespace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``--namespace`` joins the roots into one scan, as every gate joins them."""
    monkeypatch.chdir(tmp_path)
    for portion, module in (("a", "x"), ("b", "y")):
        folder = tmp_path / portion / "ns"
        folder.mkdir(parents=True)
        (folder / f"{module}.py").write_text("from __future__ import annotations\n")
    project = '[project]\nname = "ns"\nversion = "0.1.0"\n' + NAMESPACE
    (tmp_path / "pyproject.toml").write_text(project)
    subprocess.run([program("git"), "init", "-q", str(tmp_path)], check=True)
    assert main(["--json", "status", "a/ns", "b/ns", "--namespace", "ns"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["goal"] == {"checks": 1, "met": 1}


def test_a_partial_last_audit_line_names_the_file_and_the_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "layers-audit.jsonl", '{"ts": "2026-12-01T00:00:00Z", "verd')
    code, err = _refused(package, capsys)
    assert code == 2
    assert "layers-audit.jsonl" in err
    assert '"verd' in err


def test_a_legacy_root_baseline_is_read_in_place_and_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    legacy = tmp_path / ".oo-baseline.json"
    legacy.write_text(json.dumps({"src/pkg/core.py": {}, "src/pkg/__init__.py": {}}))
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    expected = "oo           baseline 2 rows (legacy .oo-baseline.json) last audit none"
    assert lines[0] == expected
    assert main(["status", str(package), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["gates"]["oo"]["legacy"] == [".oo-baseline.json"]
    assert report["gates"]["coupling"]["legacy"] == []
    assert legacy.is_file()
    assert not (tmp_path / ".punt-labs").exists()


def test_a_linked_state_directory_is_refused_as_the_gates_refuse_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / ".punt-labs").mkdir()
    (tmp_path / ".punt-labs" / "oo-ratchet").symlink_to(elsewhere)
    code, err = _refused(package, capsys)
    assert code == 2
    assert ".punt-labs/oo-ratchet is a symbolic link" in err


def test_a_malformed_advisor_table_fails_closed_as_goal_show_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    with (tmp_path / "pyproject.toml").open("a") as handle:
        handle.write("\n[tool.oo-ratchet.goal.llm]\nbogus = 1\n")
    assert main(["goal", "show", str(package)]) == 2
    capsys.readouterr()
    code, _err = _refused(package, capsys)
    assert code == 2


def test_a_state_file_in_two_places_is_refused_as_the_gates_refuse_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "oo-baseline.json", "{}")
    (tmp_path / ".oo-baseline.json").write_text("{}")
    code, err = _refused(package, capsys)
    assert code == 2
    assert "state file in two places: .oo-baseline.json" in err
    assert (tmp_path / ".oo-baseline.json").is_file()


def test_each_gate_is_read_from_the_root_that_gate_uses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """From a parent checkout, oo, coupling and suppressions read the parent's
    files (their root is the working directory's repository) and layers reads
    the nested checkout's (its root is the repository holding the source)."""
    monkeypatch.chdir(tmp_path)
    subprocess.run([program("git"), "init", "-q", str(tmp_path)], check=True)
    inner = tmp_path / "inner"
    package = _project(inner)
    _state(tmp_path, "oo-baseline.json", json.dumps({"inner/src/pkg/core.py": {}}))
    _state(tmp_path, "suppression-baseline.json", json.dumps({"total": 7}))
    _state(tmp_path, "layers-baseline.json", json.dumps({"a": ["b"]}))
    _full_state(inner)
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:4] == [
        "oo           baseline 1 rows     last audit none",
        "coupling     baseline none       last audit none",
        "suppressions baseline total 7    last audit none",
        "layers       baseline 2 edges    last audit none",
    ]
    assert main(["oo", "log", str(package)]) == 0
    assert "no audit log" in capsys.readouterr().out.lower()


def test_outside_a_repository_layers_has_no_state_and_the_rest_read_the_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The layers gate refuses to run outside a repository, so it has no state;
    the other gates take the working directory as their root."""
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    (tmp_path / ".git").rename(tmp_path / "moved-git")
    _full_state(tmp_path)
    assert main(["layers", "check", str(package)]) == 1
    assert "is not inside a git repository" in capsys.readouterr().out
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("oo           baseline 2 rows ")
    assert lines[3] == "layers       baseline none       last audit none"


def test_a_repository_git_refuses_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    git_dir = tmp_path / ".git"
    git_dir.rename(tmp_path / "moved-git")
    git_dir.write_text(f"gitdir: {tmp_path / 'absent'}\n")
    code, err = _refused(package, capsys)
    assert code == 2
    assert "git refused the repository" in err


def test_a_corrupt_suppression_ledger_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "suppression-relax.json", json.dumps({"file": "x"}))
    code, err = _refused(package, capsys)
    assert code == 2
    assert "suppression-relax.json" in err


def test_a_suppression_ledger_entry_the_gate_rejects_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    entry = {"file": "a.py", "ceiling": 2.5, "justify": "j", "added_at": "t"}
    _state(tmp_path, "suppression-relax.json", json.dumps([entry]))
    code, err = _refused(package, capsys)
    assert code == 2
    assert "non-integer ceiling for 'a.py'" in err


def test_a_valid_suppression_ledger_changes_nothing_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _full_state(tmp_path)
    entry = {"file": "a.py", "ceiling": 2, "justify": "j", "added_at": "t"}
    _state(tmp_path, "suppression-relax.json", json.dumps([entry]))
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2] == "suppressions baseline total 3    last audit 2026-12-02 update"


def test_an_empty_goal_table_is_refused_as_goal_show_refuses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path, goal=False)
    with (tmp_path / "pyproject.toml").open("a") as handle:
        handle.write("\n[tool.oo-ratchet.goal]\n")
    assert main(["goal", "show", str(package)]) == 2
    shown = capsys.readouterr().err
    code, err = _refused(package, capsys)
    assert code == 2
    assert "no [tool.oo-ratchet.goal] table" in shown
    assert "no [tool.oo-ratchet.goal] table" in err


def test_an_oo_ratchet_table_without_a_goal_is_no_goal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path, goal=False)
    with (tmp_path / "pyproject.toml").open("a") as handle:
        handle.write('\n[tool.oo-ratchet.layers]\nentry = ["pkg", "pkg.core"]\n')
    assert main(["status", str(package)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "goal         none declared"


class _HungError(Exception):
    """Status did not return in time: it blocked on a state file."""


def _alarm(_signum: int, _frame: object) -> None:
    raise _HungError


def _within_ten_seconds(package: Path, capsys: pytest.CaptureFixture[str]) -> str:
    """Run status on ``package``; assert it exits 2 promptly and return stderr."""
    previous = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(10)
    try:
        code, err = _refused(package, capsys)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    assert code == 2
    return err


def test_a_fifo_at_a_baseline_path_is_refused_without_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    folder = tmp_path / ".punt-labs" / "oo-ratchet"
    folder.mkdir(parents=True)
    os.mkfifo(folder / "oo-baseline.json")
    err = _within_ten_seconds(package, capsys)
    assert "oo-baseline.json" in err
    assert "not a regular file" in err


def test_a_fifo_at_a_legacy_path_is_refused_without_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    os.mkfifo(tmp_path / ".suppression-relax.json")
    err = _within_ten_seconds(package, capsys)
    assert ".suppression-relax.json" in err


def test_a_directory_at_a_baseline_path_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    (tmp_path / ".punt-labs" / "oo-ratchet" / "coupling-baseline.json").mkdir(
        parents=True
    )
    code, err = _refused(package, capsys)
    assert code == 2
    assert "coupling-baseline.json" in err
    assert "not a regular file" in err


def test_a_dangling_symlink_at_a_baseline_path_is_refused_not_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    folder = tmp_path / ".punt-labs" / "oo-ratchet"
    folder.mkdir(parents=True)
    (folder / "oo-baseline.json").symlink_to(tmp_path / "gone.json")
    code, err = _refused(package, capsys)
    assert code == 2
    assert "oo-baseline.json" in err


def test_a_linked_regular_state_file_is_still_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    target = tmp_path / "kept.json"
    target.write_text(json.dumps({"total": 4}))
    folder = tmp_path / ".punt-labs" / "oo-ratchet"
    folder.mkdir(parents=True)
    (folder / "suppression-baseline.json").symlink_to(target)
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2].startswith("suppressions baseline total 4 ")


HUGE = "1" * 5000
"""An integer past Python's int-string digit limit, which ``json.loads`` refuses."""


def _refused_as_json(package: Path, capsys: pytest.CaptureFixture[str]) -> str:
    """Run ``status --json``; assert exit 2 and one error object; return the error."""
    code = main(["status", str(package), "--json"])
    out = capsys.readouterr().out
    assert code == 2
    document = json.loads(out)
    assert list(document) == ["error"]
    error: str = document["error"]
    return error


def test_a_huge_integer_in_a_baseline_is_refused_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "oo-baseline.json", '{"a.py": {"module_size": ' + HUGE + "}}")
    assert (
        "unreadable baseline .punt-labs/oo-ratchet/oo-baseline.json"
        in _refused_as_json(package, capsys)
    )


def test_a_huge_integer_in_each_baseline_format_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "suppression-baseline.json", '{"total": ' + HUGE + "}")
    error = _refused_as_json(package, capsys)
    assert "unreadable suppression baseline file" in error
    assert ".punt-labs/oo-ratchet/suppression-baseline.json" in error
    (tmp_path / ".punt-labs" / "oo-ratchet" / "suppression-baseline.json").unlink()
    _state(tmp_path, "layers-baseline.json", '{"a": [' + HUGE + "]}")
    assert "unreadable layers baseline" in _refused_as_json(package, capsys)


def test_a_huge_integer_in_an_audit_is_refused_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    _state(tmp_path, "oo-audit.jsonl", '{"files_scored": ' + HUGE + "}\n")
    error = _refused_as_json(package, capsys)
    assert "oo-audit.jsonl" in error
    assert "malformed audit entry" in error
    (tmp_path / ".punt-labs" / "oo-ratchet" / "oo-audit.jsonl").unlink()
    _state(tmp_path, "suppression-audit.jsonl", '{"total": ' + HUGE + "}\n")
    error = _refused_as_json(package, capsys)
    assert "suppression-audit.jsonl" in error
    assert "malformed audit entry" in error


def test_a_huge_integer_in_the_relax_ledger_is_refused_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    entry = (
        '[{"file": "a.py", "ceiling": ' + HUGE + ', "justify": "j", "added_at": "t"}]'
    )
    _state(tmp_path, "suppression-relax.json", entry)
    error = _refused_as_json(package, capsys)
    assert "unreadable suppression relax ledger" in error
    assert ".punt-labs/oo-ratchet/suppression-relax.json" in error


def test_a_legacy_relax_ledger_is_named_in_text_and_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    entry = {"file": "a.py", "ceiling": 2, "justify": "j", "added_at": "t"}
    (tmp_path / ".suppression-relax.json").write_text(json.dumps([entry]))
    assert main(["status", str(package)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2] == (
        "suppressions baseline none       last audit none"
        " (legacy .suppression-relax.json)"
    )
    assert main(["status", str(package), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["gates"]["suppressions"]["legacy"] == [".suppression-relax.json"]
    assert report["gates"]["oo"]["legacy"] == []


def test_an_empty_legacy_audit_is_named_in_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty audit at its legacy root path differs from a missing one."""
    monkeypatch.chdir(tmp_path)
    package = _project(tmp_path)
    (tmp_path / ".oo-audit.jsonl").write_text("")
    assert main(["status", str(package)]) == 0
    first = capsys.readouterr().out.splitlines()[0]
    assert first.endswith("last audit none (legacy .oo-audit.jsonl)"), first
