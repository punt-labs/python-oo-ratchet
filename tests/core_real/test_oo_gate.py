"""The OO gate on the shared core, run on real git repositories.

Each scenario builds a real repository, copies it, and runs an argument list
through ``oo_ratchet.oo.cli.main`` on the copy. The expected exit code, stdout
and state files are in ``oo_gate_golden.json``: the output of the previous
per-gate implementation. Commit b3fd2f7 ran these 74 invocations through both
implementations and compared exit code, stdout and both state files, with
timestamps and commit hashes masked, before the old code was deleted. The
scenario also states the code and a line of output it expects.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main
from tests.oo.test_oo_ratchet import (
    BROKEN,
    GOOD,
    GOOD_VARIANT,
    MODEST,
    NEARLY_WORSE,
    OFF_TARGET,
    OFF_TARGET_VARIANT,
    WORSE,
    GitFixture,
)
from tests.state_files import write_state

pytestmark = pytest.mark.slow

GOLDEN: dict[str, dict[str, object]] = json.loads(
    (Path(__file__).parent / "oo_gate_golden.json").read_text()
)
STATE = (
    ".punt-labs/oo-ratchet/oo-baseline.json",
    ".punt-labs/oo-ratchet/oo-audit.jsonl",
)
STAMP = re.compile(r'"ts":"[^"]*"')
SHA = re.compile(r'"commit":"[0-9a-f]+"')
LOG_ROW = re.compile(r"\d{4}-\d\d-\d\dT[\d:]+Z +[0-9a-f]{7,40}")


@dataclass
class Calls:
    """Which invocation of the running test comes next."""

    name: str = ""
    count: int = 0

    def next_key(self) -> str:
        key = f"{self.name}#{self.count}"
        self.count += 1
        return key


CALLS = Calls()


@dataclass(frozen=True)
class Run:
    """What one invocation produced."""

    code: int
    out: str
    state: dict[str, str | None]


@pytest.fixture
def fx(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> GitFixture:
    CALLS.name, CALLS.count = request.node.name, 0
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)  # CI refuses writes
    return GitFixture(tmp_path / "work")


def observe(root: Path, code: int, out: str) -> Run:
    state: dict[str, str | None] = {}
    for name in STATE:
        path = root / name
        text = path.read_text() if path.exists() else None
        state[name] = (
            None
            if text is None
            else SHA.sub('"commit":"C"', STAMP.sub('"ts":"T"', text))
        )
    return Run(code, LOG_ROW.sub("T C", out.replace(str(root), "<root>")), state)


def both(
    fx: GitFixture,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    *,
    code: int,
    has: str = "",
    same_text: bool = True,
) -> Run:
    """Run ``argv`` on a copy of the repository and check the recorded result."""
    copy = fx.root.parent / "copy"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(fx.root, copy, symlinks=True)
    os.chdir(copy)
    capsys.readouterr()
    result = observe(copy, main(argv), capsys.readouterr().out)
    os.chdir(fx.root)
    expected = GOLDEN[CALLS.next_key()]
    assert result.code == code == expected["code"], result.out
    assert has in result.out, result.out
    assert result.state == expected["state"]
    if same_text:
        assert result.out == expected["out"]
    else:
        assert "FAIL" in result.out
    return result


def check(
    base: str, *flags: str, require: bool = True, target: str = "sub"
) -> list[str]:
    argv = ["oo", "check", target, "--base-ref", base, *flags]
    return [*argv, "--require-base"] if require else argv


def start(fx: GitFixture, content: str) -> str:
    fx.write("sub/w.py", content)
    fx.snapshot("sub")
    return fx.commit("base")


def change(fx: GitFixture, content: str, message: str = "change") -> None:
    fx.write("sub/w.py", content)
    fx.snapshot("sub")
    fx.commit(message)


# --- check ------------------------------------------------------------------


def test_check_regression(fx: GitFixture, capsys: pytest.CaptureFixture[str]) -> None:
    base = start(fx, GOOD)
    change(fx, WORSE)
    both(fx, capsys, check(base), code=1, has="FAIL: regression detected")


def test_check_improvement(fx: GitFixture, capsys: pytest.CaptureFixture[str]) -> None:
    base = start(fx, WORSE)
    change(fx, GOOD)
    both(fx, capsys, check(base), code=0, has="PASS: at least one metric improved")


def test_check_neutral_change_needs_the_flag(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    # Every metric is at target, so the gate demands no improvement: the change passes.
    base = start(fx, GOOD)
    change(fx, GOOD_VARIANT)
    both(
        fx,
        capsys,
        check(base),
        code=0,
        has="PASS: all touched files at target, no regressions",
    )
    both(fx, capsys, check(base, "--allow-no-improvement"), code=0, has="at target")


def test_check_neutral_change_off_target_needs_an_improvement(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, OFF_TARGET)
    change(fx, OFF_TARGET_VARIANT)
    capsys.readouterr()
    assert main(check(base)) == 1
    assert "FAIL: no metric improved on any touched file" in capsys.readouterr().out
    assert main(check(base, "--allow-no-improvement")) == 0
    assert "must-improve gate waived" in capsys.readouterr().out


def test_check_baseline_not_locked(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, WORSE)
    fx.write("sub/w.py", GOOD)
    fx.commit("improve without update")
    both(fx, capsys, check(base), code=1, has="baseline out of date -- run make")


def test_check_new_file_without_row(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    fx.write("sub/new.py", GOOD)
    fx.commit("add a file, no row")
    both(fx, capsys, check(base), code=1, has="not in baseline")


def test_check_new_file_with_row_is_judged_by_target(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    fx.write("sub/new.py", MODEST)
    fx.snapshot("sub")
    fx.commit("add a file inside every target")
    both(fx, capsys, check(base), code=0)
    fx.write("sub/third.py", GOOD)
    fx.snapshot("sub")
    fx.commit("add a clean file")
    both(fx, capsys, check(base), code=0, has="NEW")


def test_check_relax_waives(fx: GitFixture, capsys: pytest.CaptureFixture[str]) -> None:
    base = start(fx, GOOD)
    fx.write("sub/w.py", WORSE)
    both(
        fx,
        capsys,
        [
            "oo",
            "relax",
            "sub",
            "--file",
            "sub/w.py",
            "--justify",
            "debt",
            "--source",
            "t",
        ],
        code=0,
        has="Relaxed sub/w.py (reason: debt)",
    )
    assert main(["oo", "relax", "sub", "--file", "sub/w.py", "--justify", "debt"]) == 0
    fx.commit("relax")
    both(fx, capsys, check(base), code=0, has="RELAXED")


def test_check_relaxation_in_base_log_is_history(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    fx.snapshot("sub")
    record = {"verdict": "relaxed", "deltas": {"sub/w.py": {"max_complexity": [1, 2]}}}
    write_state(
        fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl", json.dumps(record) + "\n"
    )
    base = fx.commit("base with an old relaxation")
    change(fx, WORSE)
    both(fx, capsys, check(base), code=1, has="regression detected")


def test_check_reverted_file_keeps_rewritten_row(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, WORSE)
    change(fx, GOOD, "improve")
    fx.write("sub/w.py", WORSE)
    fx.commit("revert code only")
    both(fx, capsys, check(base), code=1, has="baseline out of date")


def test_check_rename_carries_the_base_row(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    # NEARLY_WORSE to WORSE: git still pairs the paths, and 11 -> 12 is worse.
    base = start(fx, NEARLY_WORSE)
    fx.move("sub/w.py", "sub/w2.py")
    fx.write("sub/w2.py", WORSE)
    fx.snapshot("sub")
    fx.commit("rename and worsen")
    both(fx, capsys, check(base), code=1, has="regression detected")


def incomplete(capsys: pytest.CaptureFixture[str], argv: list[str], file: str) -> None:
    """``argv`` stops on an incomplete scan: exit 2, the file named on stderr."""
    capsys.readouterr()
    assert main(argv) == 2
    captured = capsys.readouterr()
    verb = " ".join(argv[:2])
    message = f"oo-ratchet {verb}: error: incomplete scan: {file} could not be parsed"
    assert message in captured.err
    assert captured.out == ""


def test_check_parse_error_in_touched_file(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    fx.write("sub/w.py", BROKEN)
    fx.commit("break it")
    incomplete(capsys, check(base), "sub/w.py")


def test_check_no_python_touched(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    fx.write("README.md", "docs\n")
    fx.commit("docs")
    both(fx, capsys, check(base), code=0, has="No Python files touched")


def test_check_untouched_with_rewritten_stale_row(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    fx.write_baseline({"sub/w.py": {"max_complexity": 9.0}})
    fx.write("README.md", "docs\n")
    fx.commit("hand-edit a row")
    both(fx, capsys, check(base), code=1, has="baseline out of date")


# --- check: the base --------------------------------------------------------


def test_check_base_does_not_resolve(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    start(fx, GOOD)
    both(
        fx,
        capsys,
        check("nosuchref"),
        code=1,
        has="cannot resolve --base-ref nosuchref and --require-base is set",
    )
    both(
        fx,
        capsys,
        check("nosuchref", require=False),
        code=1,
        has=(
            "FAIL: cannot resolve --base-ref nosuchref with an in-tree baseline present"
        ),
    )


def test_check_first_adoption_passes(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    fx.commit("no baseline anywhere")
    both(
        fx,
        capsys,
        ["oo", "check", "sub"],
        code=0,
        has="No base and no in-tree baseline -- first-adoption bootstrap pass",
    )


def test_check_base_without_baseline(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    base = fx.commit("before adoption")
    fx.snapshot("sub")
    fx.commit("adopt")
    both(
        fx,
        capsys,
        check(base, require=False),
        code=1,
        has="origin/main is unresolvable with an in-tree baseline present",
    )
    both(
        fx,
        capsys,
        check(base, "--tripwire", require=False),
        code=0,
        has="Base predates baseline adoption on push tripwire",
    )
    fx.set_origin_main(base)
    both(
        fx,
        capsys,
        check(base, require=False),
        code=0,
        has="No baseline at base or origin/main tip -- first-adoption",
    )


def test_check_base_without_baseline_and_baseline_on_main(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    base = fx.commit("before adoption")
    fx.snapshot("sub")
    tip = fx.commit("adopt")
    fx.set_origin_main(tip)
    both(
        fx,
        capsys,
        check(base, require=False),
        code=1,
        has="base commit predates baseline adoption; rebase onto current main",
    )


def test_check_tripwire_without_in_tree_baseline(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    base = fx.commit("no baseline")
    both(
        fx,
        capsys,
        check(base, "--tripwire", require=False),
        code=1,
        has="--tripwire with no baseline on main; only the adoption commit",
    )


def test_check_base_without_baseline_and_nothing_adopted(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    base = fx.commit("no baseline anywhere")
    both(
        fx,
        capsys,
        check(base, require=False),
        code=0,
        has="No base baseline and no origin/main -- first-adoption bootstrap pass",
    )


def test_check_empty_base_baseline(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    fx.write_baseline({})
    base = fx.commit("empty baseline")
    fx.snapshot("sub")
    fx.commit("fill it")
    both(fx, capsys, check(base), code=1, has="base baseline is empty")
    both(fx, capsys, check(base, require=False), code=0)


def test_check_corrupt_state_fails_closed(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    fx.write(".punt-labs/oo-ratchet/oo-baseline.json", '{"sub/w.py": "garbage"}')
    base = fx.commit("nested non-dict base baseline")
    fx.snapshot("sub")
    fx.write("sub/w.py", WORSE)
    fx.commit("valid in-tree baseline and regress")
    both(fx, capsys, check(base), code=1, has="FAIL", same_text=False)
    fx.write(".punt-labs/oo-ratchet/oo-baseline.json", "{ not json")
    both(fx, capsys, check(base), code=1, has="unreadable baseline file")
    fx.write(".punt-labs/oo-ratchet/oo-baseline.json", "[1]")
    both(fx, capsys, check(base), code=1, has="non-dict baseline file")
    fx.write(".punt-labs/oo-ratchet/oo-baseline.json", '{"sub/w.py": "x"}')
    both(fx, capsys, check(base), code=1, has="non-dict entry in baseline file")
    fx.write(
        ".punt-labs/oo-ratchet/oo-baseline.json", '{"sub/w.py": {"module_size": true}}'
    )
    both(fx, capsys, check(base), code=1, has="non-numeric metric in baseline file")


def test_corrupt_audit_log_fails_closed(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    change(fx, WORSE)
    fx.write(".punt-labs/oo-ratchet/oo-audit.jsonl", "<<<<<<< not json\n")
    fx.commit("conflict marker")
    both(fx, capsys, check(base), code=1, has="malformed audit entry")


def test_target_missing_and_unscorable(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    # A missing source is an input error: exit 2, nothing on stdout, no state.
    both(fx, capsys, check(base, target="nope"), code=2)
    assert main(check(base, target="nope")) == 2
    err = capsys.readouterr().err
    assert "oo-ratchet oo check: error: Not found: nope" in err
    fx.write("sub/bad.py", BROKEN)
    # A single unparseable file is an incomplete scan (exit 2 at the CLI),
    # as a directory holding it is.
    incomplete(capsys, check(base, target="sub/bad.py"), "sub/bad.py")


# --- update, reconcile ------------------------------------------------------


def update(base: str, *flags: str) -> list[str]:
    return ["oo", "update", "sub", "--base-ref", base, "--require-base", *flags]


def test_update_refuses_a_regression(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    fx.write("sub/w.py", WORSE)
    fx.commit("regress")
    both(fx, capsys, update(base), code=1, has="REFUSED (1 files):")


def test_update_writes_an_improvement(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, WORSE)
    fx.write("sub/w.py", GOOD)
    fx.commit("improve")
    both(fx, capsys, update(base, "--source", "PR-1"), code=0, has="files improved: 1")


def test_update_backfills_a_missing_row(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/other.py", GOOD)
    start(fx, WORSE)
    rows = json.loads((fx.root / ".punt-labs/oo-ratchet/oo-baseline.json").read_text())
    rows.pop("sub/other.py")
    fx.write_baseline(rows)
    base = fx.commit("without other.py")
    fx.write("sub/w.py", GOOD)
    fx.commit("improve w")
    both(fx, capsys, update(base), code=0, has="  backfilled: sub/other.py")


def test_update_carries_a_rename_and_drops_deleted_rows(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/gone.py", GOOD)
    base = start(fx, WORSE)
    fx.move("sub/w.py", "sub/w2.py")
    fx.write("sub/w2.py", GOOD)
    (fx.root / "sub/gone.py").unlink()
    fx.commit("rename, improve, delete")
    both(fx, capsys, update(base), code=0, has="files removed:  2")


def test_update_refuses_a_worsened_rename(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, NEARLY_WORSE)
    fx.move("sub/w.py", "sub/w2.py")
    fx.write("sub/w2.py", WORSE)
    fx.commit("rename and worsen")
    both(fx, capsys, update(base), code=1, has="REFUSED")


def test_update_stops_on_an_unparseable_file(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    fx.write("sub/w.py", BROKEN)
    fx.commit("break it")
    before = (fx.root / STATE[0]).read_text()
    incomplete(capsys, update(base), "sub/w.py")
    assert (fx.root / STATE[0]).read_text() == before


def test_update_without_a_base(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    start(fx, GOOD)
    both(
        fx,
        capsys,
        ["oo", "update", "sub", "--base-ref", "nosuchref", "--require-base"],
        code=1,
        has="cannot resolve --base-ref nosuchref and --require-base is set",
    )
    both(
        fx,
        capsys,
        ["oo", "update", "sub", "--base-ref", "nosuchref"],
        code=1,
        has=(
            "FAIL: cannot resolve --base-ref nosuchref with an in-tree baseline "
            "present; run `oo reconcile` for an intentional whole-tree sweep"
        ),
    )


def test_update_first_adoption_bootstraps(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    fx.commit("no baseline")
    both(fx, capsys, ["oo", "update", "sub"], code=0, has="Baseline updated")


def test_writes_are_refused_under_ci(
    fx: GitFixture, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    base = start(fx, WORSE)
    fx.write("sub/w.py", GOOD)
    fx.commit("improve")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    refusal = "refusing to write baseline under GITHUB_ACTIONS"
    both(fx, capsys, update(base), code=1, has=refusal)
    both(fx, capsys, ["oo", "rebaseline", "sub", "--reason", "r"], code=1, has=refusal)
    both(fx, capsys, ["oo", "reconcile", "sub"], code=1, has=refusal)
    both(
        fx,
        capsys,
        ["oo", "relax", "sub", "--file", "sub/w.py", "--justify", "x"],
        code=1,
    )
    both(
        fx,
        capsys,
        ["oo", "rebaseline", "sub", "--file", "sub/w.py", "--reason", "x"],
        code=1,
        has=refusal,
    )
    both(fx, capsys, update(base, "--allow-ci-write"), code=0, has="Baseline updated")


def test_reconcile_prunes_and_refuses(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/gone.py", GOOD)
    fx.set_origin_main(start(fx, GOOD))
    (fx.root / "sub/gone.py").unlink()
    fx.write("sub/w.py", WORSE)
    both(fx, capsys, ["oo", "reconcile", "sub"], code=1, has="REFUSED (1 files):")
    fx.write("sub/w.py", GOOD)
    both(fx, capsys, ["oo", "reconcile", "sub"], code=0, has="files removed:  1")


def test_reconcile_with_a_base_and_a_rename(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    # WORSE to NEARLY_WORSE: git still pairs the paths, and 12 -> 11 is better.
    tip = start(fx, WORSE)
    fx.set_origin_main(tip)
    fx.move("sub/w.py", "sub/w2.py")
    fx.write("sub/w2.py", NEARLY_WORSE)
    fx.commit("rename and improve")
    both(fx, capsys, ["oo", "reconcile", "sub"], code=0, has="files improved: 1")


def test_reconcile_without_a_base(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    start(fx, GOOD)
    both(
        fx,
        capsys,
        ["oo", "reconcile", "sub"],
        code=1,
        has="cannot resolve base for reconcile",
    )


def test_reconcile_first_adoption(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    fx.commit("nothing yet")
    both(fx, capsys, ["oo", "reconcile", "sub"], code=0, has="Baseline updated")


# --- relax, bless, rebaseline -----------------------------------------------


def test_relax_refusals(fx: GitFixture, capsys: pytest.CaptureFixture[str]) -> None:
    start(fx, GOOD)
    both(
        fx,
        capsys,
        ["oo", "relax", "sub", "--file", "sub/w.py", "--justify", " "],
        code=1,
        has="relax requires a non-empty --justify",
    )
    assert main(["oo", "relax", "sub", "--file", "sub/w.py"]) == 2
    assert "Missing option '--justify'" in capsys.readouterr().err
    both(
        fx,
        capsys,
        ["oo", "relax", "sub", "--file", "sub/nope.py", "--justify", "x"],
        code=1,
        has="not a scored file: sub/nope.py",
    )
    both(
        fx,
        capsys,
        ["oo", "relax", "sub", "--file", "sub/w.py", "--justify", "x"],
        code=1,
        has="nothing to relax for sub/w.py",
    )
    fx.write("sub/new.py", GOOD)
    both(
        fx,
        capsys,
        ["oo", "relax", "sub", "--file", "sub/new.py", "--justify", "x"],
        code=1,
        has="has no baseline entry to relax",
    )


def test_relax_writes_the_loosened_row(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    start(fx, GOOD)
    fx.write("sub/w.py", WORSE)
    both(
        fx,
        capsys,
        [
            "oo",
            "relax",
            "sub",
            "--file",
            "sub/w.py",
            "--justify",
            "debt",
            "--source",
            "PR-2",
        ],
        code=0,
        has="  baseline: <root>/.punt-labs/oo-ratchet/oo-baseline.json",
    )


def bless(*paths: str, reason: str = "needed") -> list[str]:
    files = [arg for path in paths for arg in ("--file", path)]
    return ["oo", "rebaseline", "sub", *files, "--reason", reason]


def test_bless_accepts_and_audits(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    start(fx, GOOD)
    fx.write("sub/w.py", MODEST)
    both(
        fx,
        capsys,
        bless("sub/w.py", "./sub/w.py", reason="why"),
        code=0,
        has="Baseline blessed for 2 file(s) (reason: why):",
    )


def test_bless_refuses_an_over_cap_regression(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/w.py", GOOD)
    fx.write("sub/z.py", GOOD)
    start(fx, GOOD)
    nested = "".join(f"{'    ' * (i + 2)}if self._n > {i}:\n" for i in range(12))
    body = WORSE.replace(
        '        return "neg"\n',
        f'        return "neg"\n\n    def deep(self) -> int:\n{nested}'
        f"{'    ' * 14}return 1\n        return 0\n",
    )
    fx.write("sub/w.py", body)
    both(
        fx,
        capsys,
        bless("sub/w.py", "sub/z.py", "sub/absent.py"),
        code=1,
        has="REFUSED (",
    )


def test_bless_guards_run_before_scoring(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    start(fx, GOOD)
    blank_reason = ["oo", "rebaseline", "nope", "--file", "sub/w.py", "--reason", " "]
    assert main(blank_reason) == 2
    assert "rebaseline --file requires a non-blank --reason" in capsys.readouterr().err
    assert main(["oo", "rebaseline", "nope", "--file", "", "--reason", "x"]) == 2
    assert "a blank path names no file" in capsys.readouterr().err


def test_rebaseline_resets_the_baseline(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fx.write("sub/gone.py", GOOD)
    start(fx, GOOD)
    (fx.root / "sub/gone.py").unlink()
    fx.write("sub/w.py", WORSE)
    both(
        fx,
        capsys,
        ["oo", "rebaseline", "sub", "--reason", "r", "--source", "PR-3"],
        code=0,
        has="files scored: 1",
    )


# --- views ------------------------------------------------------------------


def test_views(fx: GitFixture, capsys: pytest.CaptureFixture[str]) -> None:
    start(fx, GOOD)
    both(fx, capsys, ["oo", "show", "sub", "--json"], code=0, has='"per_file"')
    both(fx, capsys, ["oo", "show", "sub"], code=0, has="Metric")
    both(
        fx,
        capsys,
        ["oo", "show", "sub", "--per-file"],
        code=0,
        has="Per-file breakdown",
    )
    both(fx, capsys, ["oo", "audit", "sub"], code=0, has="baseline complete")
    both(fx, capsys, ["oo", "log", "sub"], code=0, has="No audit log found")
    both(fx, capsys, ["oo", "rebaseline", "sub", "--reason", "r"], code=0)
    fx.write("sub/w.py", WORSE)
    fx.write("sub/extra.py", GOOD)
    both(
        fx,
        capsys,
        ["oo", "audit", "sub"],
        code=1,
        has="files missing from baseline",
    )
    fx.write("sub/w.py", BROKEN)
    both(fx, capsys, ["oo", "show", "sub", "--json"], code=2, has="error")


def test_log_lists_the_history(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    start(fx, GOOD)
    fx.write("sub/w.py", WORSE)
    capsys.readouterr()
    assert main(["oo", "rebaseline", "sub", "--reason", "r"]) == 0
    both(fx, capsys, ["oo", "log", "sub"], code=0, has="rebaseline")


def test_check_audit_entries_with_odd_deltas_waive_nothing(
    fx: GitFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    base = start(fx, GOOD)
    change(fx, WORSE)
    odd = [
        {"verdict": "relaxed", "deltas": [1]},
        {"verdict": "relaxed", "deltas": {"sub/w.py": "max_complexity"}},
        {"verdict": "rebaseline-files", "deltas": {"sub/w.py": ["max_complexity"]}},
    ]
    fx.write(
        ".punt-labs/oo-ratchet/oo-audit.jsonl",
        "".join(json.dumps(r) + "\n" for r in odd),
    )
    fx.commit("odd audit entries")
    both(fx, capsys, check(base), code=1, has="regression detected")
