"""The design gate on the shared core, pinned against the previous gate.

Each scenario builds a real repository and runs ``oo-ratchet design diff`` (or
``design list`` when it names no base) through ``oo_ratchet.__main__.main``.
``design_golden.json`` holds the exit code, stdout and stderr the per-gate
implementation produced for every scenario, recorded before its git code was
deleted. Regenerate only with ``UPDATE_DESIGN_GOLDEN=1`` on a trusted tree.
Commit SHAs and the temporary directory are masked, and diagnostic log lines
dropped.

The noun-verb command tree changed one thing in the record: an input error's
stderr line reads ``oo-ratchet design diff: error: ...`` where it read
``oo-ratchet design: ...``. Every exit code and every stdout is unchanged.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main
from tests.design.test_design_shadow import branchy, git, seed, write

pytestmark = pytest.mark.slow

GOLDEN = Path(__file__).with_name("design_golden.json")
SHA = re.compile(r"\b[0-9a-f]{40}\b")
LOG_LINE = re.compile(r"(?m)^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \[[A-Z]+\] .*\n")
"""A diagnostic log line echoed to stderr: its time and duration vary per run."""
DOMAIN = '[tool.oo-ratchet.layers]\ndomain=["pkg*"]\n'
OVER = branchy(11)
"""A function of complexity 12, over the OO limit of 10."""
FURTHER_OVER = branchy(12)
FLAT = "def _f(a): return a\n"
Build = Callable[[Path], list[str]]


def mask(text: str, root: Path) -> str:
    """Mask SHAs and the repository root, and drop diagnostic log lines."""
    return SHA.sub("<SHA>", LOG_LINE.sub("", text).replace(str(root), "<ROOT>"))


def side_branch(repo: Path) -> list[str]:
    seed(repo, {"model.py": "def _f(): return 1\n"})
    git(repo, "checkout", "-qb", "side")
    write(repo, {"model.py": "def f(a,b): pass\n"})
    git(repo, "add", "pkg/model.py")
    git(repo, "commit", "-qm", "side debt")
    git(repo, "checkout", "-q", "main")
    return ["--base-ref", "side"]


def unrelated(repo: Path) -> list[str]:
    seed(repo, {"model.py": "def _f(): return 1\n"})
    git(repo, "checkout", "--orphan", "unrelated")
    git(repo, "commit", "-qm", "unrelated root")
    git(repo, "checkout", "-q", "main")
    return ["--base-ref", "unrelated"]


def renamed(repo: Path) -> list[str]:
    seed(repo, {"old.py": "def f(a,b): return a\n"})
    (repo / "pkg/old.py").rename(repo / "pkg/new.py")
    return ["--base-ref", "base"]


def shadow(before: str, after: str, *extra: str) -> Build:
    def build(repo: Path) -> list[str]:
        seed(repo, {"model.py": before})
        write(repo, {"model.py": after})
        flags = ["--base-ref", "base"]
        if "--layers" in extra:
            (repo / "layers.toml").write_text(DOMAIN)
            flags += ["--layers", str(repo / "layers.toml")]
        return flags + [e for e in extra if e != "--layers"]

    return build


def broken(kind: str) -> Build:
    def build(repo: Path) -> list[str]:
        seed(repo, {"model.py": "def _f(): return 1\n"})
        if kind == "syntax":
            write(repo, {"model.py": "def broken("})
        if kind == "encoding":
            (repo / "pkg/model.py").write_bytes(b"\xff")
        if kind == "layers":
            return ["--base-ref", "base", "--layers", str(repo / "missing.toml")]
        return ["--base-ref", "missing-ref" if kind == "ref" else "base"]

    return build


def plain(repo: Path) -> list[str]:
    seed(repo, {"model.py": "import os\ndef f(a,b): pass\n"})
    return []


SCENARIOS: dict[str, Build] = {
    "tier0-size-cap": shadow("def _f(): return 1\n", "x=0\n" * 401),
    "tier0-domain-io": shadow("import math\n", "import os\n", "--layers"),
    "tier0-removed-neutral": shadow("import os\n", "import math\n", "--layers"),
    "tier1-added": shadow("def f(a: V,b: V): return a\n", "def f(a,b): return a\n"),
    "tier1-trade": shadow("def f(a,b): return a\n", "def f(a: V,b: V): return a\n"),
    "tier2-regression": shadow(OVER, FURTHER_OVER),
    "improvement": shadow(FURTHER_OVER, OVER),
    "unchanged": shadow(FLAT, FLAT),
    "unchanged-json": shadow(FLAT, FLAT, "--json"),
    "regression-json": shadow(OVER, FURTHER_OVER, "--json"),
    "empty": shadow("", ""),
    "rename": renamed,
    "divergent-ref": side_branch,
    "missing-ref": broken("ref"),
    "bad-layers": broken("layers"),
    "syntax-error": broken("syntax"),
    "encoding-error": broken("encoding"),
    "unrelated-history": unrelated,
    "no-shadow-report": plain,
}


def run_gate(
    root: Path, argv: list[str], capsys: pytest.CaptureFixture[str]
) -> dict[str, object]:
    capsys.readouterr()
    verb = "diff" if "--base-ref" in argv else "list"
    code = main(["design", verb, str(root / "pkg"), *argv])
    seen = capsys.readouterr()
    return {"code": code, "out": mask(seen.out, root), "err": mask(seen.err, root)}


def test_scenarios_match_the_recorded_gate(
    tmp_path_factory: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: dict[str, dict[str, object]] = {}
    for name, build in SCENARIOS.items():
        root = tmp_path_factory.mktemp(name.replace("-", "_"))
        git(root, "init", "-q", "-b", "main")
        (root / "pkg").mkdir()
        (root / "README.md").write_text("fixture\n")
        git(root, "add", "README.md")
        git(root, "commit", "-qm", "anchor")
        argv = build(root)
        before = git(root, "worktree", "list", "--porcelain")
        seen[name] = run_gate(root, argv, capsys)
        assert git(root, "worktree", "list", "--porcelain") == before, name
    if os.environ.get("UPDATE_DESIGN_GOLDEN") == "1":
        GOLDEN.write_text(json.dumps(seen, indent=1, sort_keys=True) + "\n")
    assert seen == json.loads(GOLDEN.read_text())


def test_not_a_directory_exits_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["design", "list", str(tmp_path / "nowhere")]) == 2
    assert "is not a directory" in capsys.readouterr().err
