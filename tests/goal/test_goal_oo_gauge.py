"""``goal show`` for the ``oo`` and ``coupling`` targets: file-level metric gaps."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.goal.metricgauge import CouplingGauge, OoGauge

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

    def test_unparseable_file_is_a_gap_not_silence(self, scratch: Scratch) -> None:
        scratch.write("src/pkg/broken.py", "def (:\n")
        gaps = OoGauge(scratch.src, scratch.root).gaps()
        found = {(g.rule, g.module) for g in gaps}
        assert ("parse-error", "src/pkg/broken.py") in found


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
