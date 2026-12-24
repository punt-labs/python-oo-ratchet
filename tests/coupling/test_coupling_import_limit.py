"""The import count is a limit: it may rise up to it, never past it (PL-1900).

A correct layering fix usually makes an outer module import one more inner one.
Comparing ``efferent_coupling`` value by value refused that, so the count is
ranked as a ceiling, while the other coupling metrics stay value by value.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as oo_ratchet_main
from oo_ratchet.core.adapters.jsonstore import JsonBaselineStore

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
        assert (
            oo_ratchet_main(
                [
                    "coupling",
                    "rebaseline",
                    "src/pkg",
                    "--reason",
                    "seat",
                    "--allow-ci-write",
                ]
            )
            == 0
        )
        return self._sandbox.commit("base")

    def imports(self, count: int) -> None:
        """Make the module import ``count`` siblings."""
        names = ", ".join(SIBLINGS[:count])
        body = f"from . import {names}\n" if count else "y = 1\n"
        # Shared lines keep git's rename detection working across a new count.
        shared = "".join(f"# shared line {n}\n" for n in range(20))
        self._sandbox.write(self.path, shared + body)

    def check(self, base: str) -> int:
        """Run ``check`` against ``base``."""
        return oo_ratchet_main(
            ["coupling", "check", "src/pkg", "--base-ref", base, "--require-base"]
        )

    def update(self, base: str) -> int:
        """Run ``update`` against ``base``."""
        return oo_ratchet_main(
            ["coupling", "update", "src/pkg", "--base-ref", base, "--allow-ci-write"]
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
        argv = [
            "coupling",
            "rebaseline",
            "src/pkg",
            "--file",
            hub.path,
            "--reason",
            "hub",
        ]
        assert oo_ratchet_main([*argv, "--base-ref", base, "--allow-ci-write"]) == 0
        audit = (git_sandbox.root / AUDIT).read_text().splitlines()
        assert (
            '"deltas":{"src/pkg/hub.py":{"efferent_coupling":[2.0,15.0]}}'
            in (audit[-1])
        )
        git_sandbox.commit("bless")
        assert hub.check(base) == 0


class TestARemovedTightCapStillBinds:
    @pytest.mark.parametrize(("module", "after"), [("hub.py", 10), ("__main__.py", 15)])
    def test_deleting_it_does_not_loosen_the_same_change(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        module: str,
        after: int,
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        hub = Hub(git_sandbox, module)
        _cap(git_sandbox, hub.path, "5")
        base = hub.seat(3)
        git_sandbox.write("pyproject.toml", "")
        hub.imports(after)
        assert hub.check(base) == 1
        assert hub.update(base) == 1

    def test_renaming_the_file_does_not_shed_it(
        self, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        hub = Hub(git_sandbox)
        _cap(git_sandbox, hub.path, "5")
        base = hub.seat(5)
        renamed = Hub(git_sandbox, "wiring.py")
        git_sandbox.run_git("mv", hub.path, renamed.path)
        git_sandbox.write("pyproject.toml", "")
        renamed.imports(6)
        git_sandbox.run_git("add", "-A")
        assert renamed.check(base) == 1

    def test_an_unreadable_base_table_lets_no_count_rise(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        hub.seat(3)
        git_sandbox.write("pyproject.toml", "[tool.oo-ratchet.coupling]\nbad = 1\n")
        base = git_sandbox.commit("broken table")
        git_sandbox.write("pyproject.toml", "")
        assert hub.check(base) == 0
        hub.imports(4)
        assert hub.check(base) == 1


class TestOddCapTablesFailCleanly:
    @pytest.mark.parametrize("digits", [401, 5000])
    def test_a_number_too_large_to_hold_is_refused_not_a_crash(
        self,
        hub: Hub,
        git_sandbox: GitSandbox,
        capsys: pytest.CaptureFixture[str],
        digits: int,
    ) -> None:
        base = hub.seat(2)
        _cap(git_sandbox, hub.path, "9" * digits)
        capsys.readouterr()
        argv = ["coupling", "check", "src/pkg", "--base-ref", base]
        assert oo_ratchet_main([*argv, "--require-base"]) == 1
        assert "FAIL:" in capsys.readouterr().out

    def test_a_tighter_cap_already_on_the_new_name_survives_a_rename(
        self, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        hub = Hub(git_sandbox)
        git_sandbox.write(
            "pyproject.toml",
            "[tool.oo-ratchet.coupling.caps]\n"
            '"src/pkg/hub.py" = { efferent_coupling = 9 }\n'
            '"src/pkg/wiring.py" = { efferent_coupling = 3 }\n',
        )
        base = hub.seat(3)
        renamed = Hub(git_sandbox, "wiring.py")
        git_sandbox.run_git("mv", hub.path, renamed.path)
        git_sandbox.write("pyproject.toml", "")
        renamed.imports(5)
        git_sandbox.run_git("add", "-A")
        assert renamed.check(base) == 1


class TestAMissingCountIsHeldToTheSameLimit:
    @staticmethod
    def _without_the_count(hub: Hub, sandbox: GitSandbox) -> str:
        hub.seat(2)
        store = sandbox.root / BASELINE
        rows = json.loads(store.read_text())
        del rows[hub.path]["efferent_coupling"]
        store.write_text(json.dumps(rows))
        return sandbox.commit("row without the count")

    def test_a_cap_raised_in_the_change_does_not_cover_it(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        base = self._without_the_count(hub, git_sandbox)
        _cap(git_sandbox, hub.path, "30")
        hub.imports(15)
        assert hub.check(base) == 1
        assert hub.update(base) == 1

    def test_a_raised_cap_does_not_cover_a_missing_metric_of_any_kind(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        hub.seat(2)
        store = git_sandbox.root / BASELINE
        rows = json.loads(store.read_text())
        del rows[hub.path]["public_names"]
        store.write_text(json.dumps(rows))
        base = git_sandbox.commit("row without public names")
        git_sandbox.write(
            "pyproject.toml",
            "[tool.oo-ratchet.coupling.caps]\n"
            f'"{hub.path}" = {{ public_names = 100 }}\n',
        )
        git_sandbox.write(hub.path, "".join(f"n{n} = 1\n" for n in range(50)))
        assert hub.check(base) == 1
        assert hub.update(base) == 1

    def test_an_unreadable_base_table_does_not_cover_it_either(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        self._without_the_count(hub, git_sandbox)
        git_sandbox.write("pyproject.toml", "[tool.oo-ratchet.coupling]\nbad = 1\n")
        base = git_sandbox.commit("broken table")
        _cap(git_sandbox, hub.path, "20")
        hub.imports(15)
        assert hub.check(base) == 1
        assert hub.update(base) == 1

    @pytest.mark.parametrize(("after", "key"), [(15, "deltas"), (8, "within_limit")])
    def test_a_bless_records_the_count_it_adds(
        self, hub: Hub, git_sandbox: GitSandbox, after: int, key: str
    ) -> None:
        base = self._without_the_count(hub, git_sandbox)
        _cap(git_sandbox, hub.path, "30")
        hub.imports(after)
        argv = [
            "coupling",
            "rebaseline",
            "src/pkg",
            "--file",
            hub.path,
            "--reason",
            "r",
        ]
        assert oo_ratchet_main([*argv, "--base-ref", base, "--allow-ci-write"]) == 0
        audit = json.loads((git_sandbox.root / AUDIT).read_text().splitlines()[-1])
        assert audit[key] == {hub.path: {"efferent_coupling": [0.0, after]}}
        git_sandbox.commit("bless")
        assert hub.check(base) == 0

    def test_a_bless_names_every_metric_it_adds(
        self, hub: Hub, git_sandbox: GitSandbox
    ) -> None:
        hub.seat(2)
        store = git_sandbox.root / BASELINE
        rows = json.loads(store.read_text())
        del rows[hub.path]["public_names"], rows[hub.path]["max_lcom"]
        store.write_text(json.dumps(rows))
        base = git_sandbox.commit("row without two metrics")
        argv = [
            "coupling",
            "rebaseline",
            "src/pkg",
            "--file",
            hub.path,
            "--reason",
            "r",
        ]
        assert oo_ratchet_main([*argv, "--base-ref", base, "--allow-ci-write"]) == 0
        audit = json.loads((git_sandbox.root / AUDIT).read_text().splitlines()[-1])
        added = {"public_names": [0.0, 0.0], "max_lcom": [0.0, 0.0]}
        assert audit["within_limit"] == {hub.path: added}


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

    @pytest.mark.parametrize("metric", ["max_lcom", "avg_lcom", "circular_imports"])
    def test_the_main_module_takes_a_cap_it_has_no_own_default_for(
        self, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch, metric: str
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        git_sandbox.write(
            "pyproject.toml",
            "[tool.oo-ratchet.coupling.caps]\n"
            f'"src/pkg/__main__.py" = {{ {metric} = 1 }}\n',
        )
        main = Hub(git_sandbox, "__main__.py")
        base = main.seat(2)
        assert main.check(base) == 0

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
        argv = [
            "coupling",
            "rebaseline",
            "src/pkg",
            "--file",
            hub.path,
            "--reason",
            "r",
        ]
        assert oo_ratchet_main([*argv, "--base-ref", base, "--allow-ci-write"]) == 0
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
        argv = [
            "coupling",
            "rebaseline",
            "src/pkg",
            "--reason",
            "r",
            "--allow-ci-write",
        ]
        assert oo_ratchet_main(argv) == 0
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
        argv = ["coupling", "relax", "src/pkg", "--file", main.path, "--justify", "r"]
        argv.append("--allow-ci-write")
        assert oo_ratchet_main(argv) == 1
        assert "nothing to relax" in capsys.readouterr().out


class TestOtherMetricsStayStrict:
    def test_an_import_cycle_may_not_appear_within_the_import_limit(
        self,
        hub: Hub,
        git_sandbox: GitSandbox,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # ``circular_imports`` is compared value by value: one import is far
        # inside the import limit, and the cycle it closes still regresses.
        base = hub.seat(0)
        hub.imports(1)
        git_sandbox.write(f"src/pkg/{SIBLINGS[0]}.py", "from . import hub\n")
        capsys.readouterr()
        assert hub.check(base) == 1
        report = capsys.readouterr().out
        regressed = [line for line in report.splitlines() if "REGRESSED" in line]
        assert regressed, report
        assert all("circular_imports" in line for line in regressed)
