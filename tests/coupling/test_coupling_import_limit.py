"""The import count is a limit: it may rise up to it, never past it (PL-1900).

A correct layering fix usually makes an outer module import one more inner one.
Comparing ``efferent_coupling`` value by value refused that, so the count is
ranked as a ceiling, while the other coupling metrics stay value by value.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.adapters.jsonstore import JsonBaselineStore
from oo_ratchet.coupling.cli import main as coupling_main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

BASELINE = ".punt-labs/oo-ratchet/coupling-baseline.json"
AUDIT = ".punt-labs/oo-ratchet/coupling-audit.jsonl"
SIBLINGS = tuple(f"m{n:02d}" for n in range(24))


class Hub:
    """A package whose one module under test imports a chosen number of siblings."""

    _sandbox: GitSandbox
    _name: str

    def __new__(cls, sandbox: GitSandbox, name: str = "hub.py") -> Hub:
        self = super().__new__(cls)
        self._sandbox = sandbox
        self._name = name
        return self

    @property
    def path(self) -> str:
        """Return the module's repository-relative path."""
        return f"src/pkg/{self._name}"

    def seat(self, imports: int) -> str:
        """Commit the package with its baseline and return the commit."""
        for sibling in SIBLINGS:
            self._sandbox.write(f"src/pkg/{sibling}.py", "x = 1\n")
        self.imports(imports)
        assert coupling_main(["src/pkg", "--rebaseline", "--allow-ci-write"]) == 0
        return self._sandbox.commit("base")

    def imports(self, count: int) -> None:
        """Make the module import ``count`` siblings."""
        names = ", ".join(SIBLINGS[:count])
        body = f"from . import {names}\n" if count else ""
        self._sandbox.write(self.path, body or "y = 1\n")

    def check(self, base: str) -> int:
        """Run ``--check`` against ``base``."""
        return coupling_main(
            ["src/pkg", "--check", "--base-ref", base, "--require-base"]
        )

    def update(self, base: str) -> int:
        """Run ``--update`` against ``base``."""
        return coupling_main(
            ["src/pkg", "--update", "--base-ref", base, "--allow-ci-write"]
        )

    def recorded(self) -> float:
        """Return the import count in the module's baseline row."""
        rows = JsonBaselineStore(self._sandbox.root / BASELINE).rows()
        return rows[self.path]["efferent_coupling"]


@pytest.fixture
def hub(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Hub:
    monkeypatch.chdir(git_sandbox.root)
    return Hub(git_sandbox)


class TestRiseWithinTheLimit:
    @pytest.mark.parametrize(("before", "after"), [(0, 1), (1, 2), (2, 10)])
    def test_passes_check_and_update_without_an_exception(
        self, hub: Hub, git_sandbox: GitSandbox, before: int, after: int
    ) -> None:
        base = hub.seat(before)
        hub.imports(after)
        assert hub.check(base) == 0
        assert hub.update(base) == 0
        assert hub.recorded() == after
        audit = (git_sandbox.root / AUDIT).read_text().splitlines()
        assert '"verdict":"pass"' in audit[-1]


class TestRisePastTheLimit:
    @pytest.mark.parametrize(("before", "after"), [(10, 11), (9, 11), (11, 12)])
    def test_fails_check_and_update_keeps_the_old_row(
        self,
        hub: Hub,
        capsys: pytest.CaptureFixture[str],
        before: int,
        after: int,
    ) -> None:
        base = hub.seat(before)
        hub.imports(after)
        capsys.readouterr()
        assert hub.check(base) == 1
        assert "efferent_coupling" in capsys.readouterr().out
        assert hub.update(base) == 1
        assert hub.recorded() == before

    def test_a_fall_that_stays_over_the_limit_passes(self, hub: Hub) -> None:
        base = hub.seat(12)
        hub.imports(11)
        assert hub.check(base) == 0


class TestTheLimitOfEachFile:
    def test_a_configured_cap_is_the_limit(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        git_sandbox.write(
            "pyproject.toml",
            "[tool.oo-ratchet.coupling.caps]\n"
            '"src/pkg/hub.py" = { efferent_coupling = 20 }\n',
        )
        base = hub.seat(12)
        hub.imports(20)
        assert hub.check(base) == 0
        hub.imports(21)
        assert hub.check(base) == 1

    def test_main_module_keeps_its_own_limit(
        self, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        main = Hub(git_sandbox, "__main__.py")
        base = main.seat(1)
        main.imports(15)
        assert main.check(base) == 0
        main.imports(16)
        assert main.check(base) == 1


def _cap(sandbox: GitSandbox, path: str, value: str) -> None:
    table = f'[tool.oo-ratchet.coupling.caps]\n"{path}" = '
    sandbox.write("pyproject.toml", f"{table}{{ efferent_coupling = {value} }}\n")


class TestARaisedCapWaitsForTheBase:
    def test_the_change_that_raises_it_cannot_use_it_unaudited(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        base = hub.seat(2)
        _cap(git_sandbox, hub.path, "20")
        hub.imports(15)
        assert hub.check(base) == 1
        assert hub.update(base) == 1
        assert hub.recorded() == 2

    def test_a_scoped_bless_records_the_loosening(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        base = hub.seat(2)
        _cap(git_sandbox, hub.path, "20")
        hub.imports(15)
        argv = ["src/pkg", "--rebaseline-files", hub.path, "--reason", "hub"]
        assert coupling_main([*argv, "--base-ref", base, "--allow-ci-write"]) == 0
        audit = (git_sandbox.root / AUDIT).read_text().splitlines()
        assert (
            '"deltas":{"src/pkg/hub.py":{"efferent_coupling":[2.0,15.0]}}'
            in (audit[-1])
        )
        git_sandbox.commit("bless")
        assert hub.check(base) == 0


class TestNothingSwitchesTheLimitOff:
    @pytest.mark.parametrize("value", ["inf", "nan"])
    def test_a_cap_that_is_not_a_finite_number_fails(
        self,
        hub: Hub,
        git_sandbox: GitSandbox,
        capsys: pytest.CaptureFixture[str],
        value: str,
    ) -> None:
        base = hub.seat(2)
        _cap(git_sandbox, hub.path, value)
        hub.imports(15)
        capsys.readouterr()
        assert hub.check(base) == 1
        assert "must be a finite number" in capsys.readouterr().out

    def test_only_the_main_module_gets_the_main_limit(
        self, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        lookalike = Hub(git_sandbox, "not__main__.py")
        base = lookalike.seat(2)
        lookalike.imports(15)
        assert lookalike.check(base) == 1

    def test_a_base_row_without_the_count_is_judged_by_the_limit(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        hub.seat(2)
        store = git_sandbox.root / BASELINE
        rows = json.loads(store.read_text())
        del rows[hub.path]["efferent_coupling"]
        store.write_text(json.dumps(rows))
        base = git_sandbox.commit("row without the count")
        hub.imports(15)
        assert hub.check(base) == 1
        assert hub.update(base) == 1


class TestAuditedWritesUseTheFilesOwnLimit:
    def test_a_bless_within_the_limit_still_names_what_changed(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        base = hub.seat(2)
        hub.imports(8)
        argv = ["src/pkg", "--rebaseline-files", hub.path, "--reason", "r"]
        assert coupling_main([*argv, "--base-ref", base, "--allow-ci-write"]) == 0
        audit = json.loads((git_sandbox.root / AUDIT).read_text().splitlines()[-1])
        assert audit["deltas"] == {}
        assert audit["within_limit"] == {hub.path: {"efferent_coupling": [2.0, 8.0]}}

    @pytest.mark.parametrize(("after", "lost"), [(14, 0), (16, 1)])
    def test_rebaseline_counts_a_file_lost_only_past_its_limit(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        after: int,
        lost: int,
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        main = Hub(git_sandbox, "__main__.py")
        main.seat(12)
        main.imports(after)
        argv = ["src/pkg", "--rebaseline", "--reason", "r", "--allow-ci-write"]
        assert coupling_main(argv) == 0
        audit = (git_sandbox.root / AUDIT).read_text().splitlines()
        assert f'"files_regressed":{lost}' in audit[-1]

    def test_relax_has_nothing_to_waive_within_the_limit(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        main = Hub(git_sandbox, "__main__.py")
        main.seat(12)
        main.imports(14)
        capsys.readouterr()
        argv = ["src/pkg", "--relax", main.path, "--justify", "r", "--allow-ci-write"]
        assert coupling_main(argv) == 1
        assert "nothing to relax" in capsys.readouterr().out


class TestOtherMetricsStayStrict:
    def test_public_names_may_not_rise_within_its_target(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        base = hub.seat(0)
        git_sandbox.write(hub.path, "y = 1\nz = 2\n")
        assert hub.check(base) == 1
