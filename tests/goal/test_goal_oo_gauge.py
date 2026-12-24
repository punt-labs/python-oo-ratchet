"""``goal show`` for the ``oo`` and ``coupling`` targets: file-level metric gaps."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Self

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.domain.goalspec import GoalSpec
from oo_ratchet.goal.gateinput import GaugeSet
from oo_ratchet.goal.metricgauge import CouplingGauge, OoGauge
from oo_ratchet.goal.metricscan import ScannedSources
from oo_ratchet.source_set import SourceSelection
from tests.conftest import GitSandbox

if TYPE_CHECKING:
    from pathlib import Path

CLEAN = "from __future__ import annotations\n\n\ndef ok() -> int:\n    return 1\n"
BAD_CLASS = "class Bad:\n    def __init__(self):\n        self.x = 1\n"
LOOP_A = "from __future__ import annotations\n\nimport pkg.loop_b\n"
LOOP_B = "from __future__ import annotations\n\nimport pkg.loop_a\n"
OO = "[tool.oo-ratchet.goal.oo]\nallow = 0\n"
OO_ENFORCE = '[tool.oo-ratchet.goal.oo]\nmode = "enforce"\nallow = 0\n'
COUPLING = '[tool.oo-ratchet.goal.coupling]\nmode = "enforce"\nallow = 0\n'


class Scratch:
    """A scratch package ``pkg`` with one clean module and one bad class."""

    _root: Path

    def __new__(cls, root: Path) -> Self:
        self = super().__new__(cls)
        self._root = root
        self.write("src/pkg/__init__.py", "from __future__ import annotations\n")
        self.write("src/pkg/clean.py", CLEAN)
        self.write("src/pkg/bad.py", BAD_CLASS)
        return self

    @property
    def root(self) -> Path:
        """Return the repository root."""
        return self._root

    @property
    def src(self) -> Path:
        """Return the package directory."""
        return self._root / "src" / "pkg"

    def write(self, name: str, text: str) -> None:
        """Write ``text`` to ``name`` under the scratch root."""
        path = self._root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def target(self, toml: str) -> None:
        """Write the pyproject holding ``toml``."""
        self.write("pyproject.toml", toml)

    def loop(self) -> None:
        """Add two modules that import each other."""
        self.write("src/pkg/loop_a.py", LOOP_A)
        self.write("src/pkg/loop_b.py", LOOP_B)

    def show(self, capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
        """Run ``goal show`` and return the exit code, stdout and stderr."""
        capsys.readouterr()
        code = dispatch(["goal", "show", str(self.src)])
        out = capsys.readouterr()
        return code, out.out, out.err


@pytest.fixture
def scratch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scratch:
    """Return a scratch package, with the working directory at its root."""
    monkeypatch.chdir(tmp_path)
    GitSandbox(tmp_path)  # the gates' root is the git top level: make it this dir
    return Scratch(tmp_path)


class TestOoGauge:
    def test_goal_oo_gauge_counts_metrics_over_target(self, scratch: Scratch) -> None:
        gaps = OoGauge(scratch.src, scratch.root).gaps()
        found = {(g.rule, g.module) for g in gaps}
        assert ("init_violations", "src/pkg/bad.py") in found
        assert ("public_attr_violations", "src/pkg/bad.py") in found
        assert ("future_annotations", "src/pkg/bad.py") in found
        assert ("encapsulation_ratio", "src/pkg/bad.py") in found
        assert len(gaps) == 4
        assert not [g for g in gaps if g.module.endswith("clean.py")]
        assert {g.tier for g in gaps} == {2}
        assert {g.check for g in gaps} == {"oo"}
        assert len({g.key for g in gaps}) == len(gaps)


class TestOoShow:
    def test_oo_key_is_accepted_and_advise_exits_0(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.target(OO)
        code, out, err = scratch.show(capsys)
        assert (code, err) == (0, "")
        assert "NOT MET" in out
        assert "tier 2: 4" in out
        assert "The oo check has 4 (0 allowed); it is advisory." in out

    def test_enforce_exits_1(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.target(OO_ENFORCE)
        code, out, _ = scratch.show(capsys)
        assert code == 1
        assert "enforced" in out

    def test_allow_makes_the_target_met(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.target('[tool.oo-ratchet.goal.oo]\nmode = "enforce"\nallow = 4\n')
        code, out, _ = scratch.show(capsys)
        assert code == 0
        assert "The goal is met: the oo check has 4 gaps, 4 allowed." in out

    def test_clean_package_is_met(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.write("src/pkg/bad.py", CLEAN)
        scratch.target(OO_ENFORCE)
        code, out, _ = scratch.show(capsys)
        assert code == 0
        assert "The goal is met" in out

    def test_unknown_key_in_the_oo_table_exits_2(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.target("[tool.oo-ratchet.goal.oo]\nbogus = 1\n")
        code, out, err = scratch.show(capsys)
        assert (code, out) == (2, "")
        assert "bogus" in err

    def test_missing_source_exits_2(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.target(OO)
        capsys.readouterr()
        code = dispatch(["goal", "show", str(scratch.src / "nope")])
        assert code == 2
        assert "nope" in capsys.readouterr().err

    def test_no_check_table_exits_2(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.target('[tool.oo-ratchet.goal]\nmode = "enforce"\n')
        code, _, err = scratch.show(capsys)
        assert code == 2
        assert "[tool.oo-ratchet.goal" in err


class TestUnparseableSource:
    """A file that does not parse is no answer (exit 2), never a clean file."""

    @pytest.mark.parametrize("toml", [OO, COUPLING])
    def test_unparseable_file_exits_2_naming_it(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str], toml: str
    ) -> None:
        scratch.write("src/pkg/broken.py", "def (:\n")
        scratch.target(toml)
        code, out, err = scratch.show(capsys)
        assert (code, out) == (2, "")
        assert "broken.py" in err
        assert "incomplete" in err


class TestIncompleteScan:
    """A scan that did not see the whole package is no answer, never "met"."""

    @pytest.mark.parametrize("toml", [OO_ENFORCE, COUPLING])
    def test_directory_without_python_files_exits_2(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str], toml: str
    ) -> None:
        scratch.write("empty/notes.txt", "no python here\n")
        scratch.target(toml)
        capsys.readouterr()
        code = dispatch(["goal", "show", str(scratch.root / "empty")])
        out = capsys.readouterr()
        assert (code, out.out) == (2, "")
        assert "no Python files under" in out.err
        assert "empty" in out.err

    def test_directory_without_python_files_prints_the_json_error(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.write("empty/notes.txt", "no python here\n")
        scratch.target(OO_ENFORCE)
        capsys.readouterr()
        code = dispatch(["goal", "show", str(scratch.root / "empty"), "--json"])
        body = json.loads(capsys.readouterr().out)
        assert code == 2
        assert list(body) == ["error"]
        assert "no Python files under" in body["error"]

    @pytest.mark.parametrize("toml", [OO_ENFORCE, COUPLING])
    @pytest.mark.skipif(
        os.name == "nt" or os.geteuid() == 0, reason="permissions are not enforced"
    )
    def test_unreadable_subdirectory_exits_2_naming_it(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str], toml: str
    ) -> None:
        hidden = scratch.src / "locked"
        scratch.write("src/pkg/locked/inner.py", CLEAN)
        scratch.target(toml)
        hidden.chmod(0)
        try:
            code, out, err = scratch.show(capsys)
        finally:
            hidden.chmod(0o755)
        assert (code, out) == (2, "")
        assert "locked" in err
        assert "incomplete" in err

    @pytest.mark.parametrize("toml", [OO_ENFORCE, COUPLING])
    @pytest.mark.skipif(
        os.name == "nt" or os.geteuid() == 0, reason="permissions are not enforced"
    )
    def test_unreadable_only_python_directory_is_named_not_called_empty(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str], toml: str
    ) -> None:
        scratch.write("only/locked/inner.py", CLEAN)
        scratch.target(toml)
        hidden = scratch.root / "only" / "locked"
        hidden.chmod(0)
        try:
            capsys.readouterr()
            code = dispatch(["goal", "show", str(scratch.root / "only")])
            out = capsys.readouterr()
        finally:
            hidden.chmod(0o755)
        assert (code, out.out) == (2, "")
        assert "locked" in out.err
        assert "incomplete" in out.err

    def test_layers_only_goal_starts_no_git_process(
        self,
        scratch: Scratch,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        scratch.target("[tool.oo-ratchet.goal.design]\nallow = 100\n")

        def refuse(*_args: object, **_kwargs: object) -> None:
            msg = "a goal without oo or coupling must not start git"
            raise AssertionError(msg)

        monkeypatch.setattr("subprocess.run", refuse)
        monkeypatch.setattr("subprocess.Popen", refuse)
        code, out, err = scratch.show(capsys)
        assert code == 0, err
        assert "design check" in out or "goal is met" in out


class TestMonorepoRoot:
    """The gauges use the gates' root: the git top level, not the pyproject's dir."""

    def _monorepo(self, scratch: Scratch) -> Path:
        scratch.write("sub/src/pkg/__init__.py", "from __future__ import annotations\n")
        scratch.write("sub/src/pkg/loop_a.py", LOOP_A)
        scratch.write("sub/src/pkg/loop_b.py", LOOP_B)
        scratch.write(
            "sub/pyproject.toml",
            COUPLING
            + "[tool.oo-ratchet.coupling.caps]\n"
            + '"src/pkg/loop_a.py" = { circular_imports = 1 }\n',
        )
        return scratch.root / "sub" / "src" / "pkg"

    @staticmethod
    def _gate_misses(out: str) -> set[tuple[str, str]]:
        """Return the (file, metric) pairs ``coupling --threshold`` grades FAIL."""
        misses: set[tuple[str, str]] = set()
        current = ""
        for line in out.splitlines():
            if line.startswith("  ") and line.strip().endswith(".py"):
                current = line.strip()
            elif current and line.rstrip().endswith("FAIL"):
                misses.add((current, line.split()[0]))
        return misses

    def test_goal_show_agrees_with_the_coupling_gate(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        src = self._monorepo(scratch)
        capsys.readouterr()
        assert dispatch(["coupling", "show", str(src), "--per-file"]) == 1
        gate = self._gate_misses(capsys.readouterr().out)
        assert gate == {
            ("sub/src/pkg/loop_a.py", "circular_imports"),
            ("sub/src/pkg/loop_b.py", "circular_imports"),
        }
        assert dispatch(["goal", "show", str(src), "--json"]) == 1
        row = json.loads(capsys.readouterr().out)["targets"][0]
        assert row["count"] == len(gate)
        gaps = CouplingGauge(src, scratch.root).gaps()
        assert {(g.module, g.rule) for g in gaps} == gate

    def test_goal_show_and_the_coupling_gate_agree_when_clean(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        src = self._monorepo(scratch)
        scratch.write("sub/src/pkg/loop_b.py", CLEAN)
        capsys.readouterr()
        assert dispatch(["coupling", "show", str(src), "--per-file"]) == 0
        assert self._gate_misses(capsys.readouterr().out) == set()
        assert dispatch(["goal", "show", str(src)]) == 0
        assert "The goal is met" in capsys.readouterr().out

    def test_the_root_is_the_git_top_level_of_the_source(
        self, scratch: Scratch
    ) -> None:
        src = self._monorepo(scratch)
        assert ScannedSources(SourceSelection(src)).root() == scratch.root


class TestCouplingGauge:
    def test_import_cycle_is_a_gap_per_module(self, scratch: Scratch) -> None:
        scratch.loop()
        gaps = CouplingGauge(scratch.src, scratch.root).gaps()
        cycles = {g.module for g in gaps if g.rule == "circular_imports"}
        assert cycles == {"src/pkg/loop_a.py", "src/pkg/loop_b.py"}
        assert {g.check for g in gaps} == {"coupling"}
        assert {g.tier for g in gaps} == {2}

    def test_a_configured_cap_changes_the_target_of_that_file(
        self, scratch: Scratch
    ) -> None:
        scratch.loop()
        scratch.target(
            "[tool.oo-ratchet.coupling.caps]\n"
            '"src/pkg/loop_a.py" = { circular_imports = 1 }\n'
        )
        gaps = CouplingGauge(scratch.src, scratch.root).gaps()
        cycles = {g.module for g in gaps if g.rule == "circular_imports"}
        assert cycles == {"src/pkg/loop_b.py"}

    def test_coupling_key_is_accepted_and_enforce_exits_1(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.loop()
        scratch.target(COUPLING)
        code, out, _ = scratch.show(capsys)
        assert code == 1
        assert "The coupling check has" in out

    def test_bad_coupling_config_exits_2(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.target(COUPLING + "[tool.oo-ratchet.coupling]\nbogus = 1\n")
        code, _, err = scratch.show(capsys)
        assert code == 2
        assert "bogus" in err


class TestJson:
    def test_oo_and_coupling_targets_render_with_count_and_excess(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.loop()
        scratch.target(OO + "[tool.oo-ratchet.goal.coupling]\nallow = 1\n")
        capsys.readouterr()
        assert dispatch(["goal", "show", str(scratch.src), "--json"]) == 0
        doc = json.loads(capsys.readouterr().out)
        rows = {t["check"]: t for t in doc["targets"]}
        assert (rows["oo"]["count"], rows["oo"]["excess"]) == (4, 4)
        assert (rows["coupling"]["count"], rows["coupling"]["excess"]) == (2, 1)
        assert rows["coupling"]["met"] is False
        assert doc["distance"]["total"] == 5


class TestSeveralTargets:
    def test_oo_and_coupling_are_reported_together_and_exit_is_the_worst(
        self, scratch: Scratch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        scratch.loop()
        scratch.target(OO + COUPLING)
        code, out, _ = scratch.show(capsys)
        assert code == 1
        assert "The oo check has" in out
        assert "The coupling check has" in out


class TestSelectedCheckout:
    """The count uses the checkout of the source, not the caller's."""

    @pytest.fixture
    def other(self, tmp_path_factory: pytest.TempPathFactory) -> Scratch:
        """Return a second repository, whose clean package is the caller's X."""
        root = tmp_path_factory.mktemp("other")
        GitSandbox(root)
        return Scratch(root)

    @pytest.mark.usefixtures("scratch")
    def test_oo_names_files_relative_to_the_selected_checkout(
        self, other: Scratch
    ) -> None:
        other.target(OO)
        spec = GoalSpec.from_table({"oo": {"allow": 0}})
        [(_, gauge)] = GaugeSet(spec, SourceSelection(other.src)).gauges()
        modules = {g.module for g in gauge.gaps()}
        assert modules == {"src/pkg/bad.py"}

    def test_coupling_uses_the_caps_of_the_selected_checkout(
        self,
        scratch: Scratch,
        other: Scratch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        scratch.loop()  # the caller has no caps: both modules would count
        other.loop()
        other.target(
            COUPLING
            + "[tool.oo-ratchet.coupling.caps]\n"
            + '"src/pkg/loop_a.py" = { circular_imports = 1 }\n'
        )
        capsys.readouterr()
        code = dispatch(["goal", "show", str(other.src), "--json"])
        row = json.loads(capsys.readouterr().out)["targets"][0]
        assert (code, row["count"]) == (1, 1)
