"""``suppressions update`` accepts exactly what ``suppressions check`` accepts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import NamedTuple, Self

import pytest

from oo_ratchet.__main__ import main
from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

_STATE = ".punt-labs/oo-ratchet"


def _source(count: int) -> str:
    """Return a module holding ``count`` suppressions."""
    return "".join(f"x{n} = {n}  # noqa\n" for n in range(count)) or "x = 0\n"


class Ran(NamedTuple):
    """One command's exit code and stdout."""

    code: int
    out: str


class Project:
    """A repository whose ``origin/main`` is where the branch left it."""

    _box: GitSandbox
    _capsys: pytest.CaptureFixture[str]

    def __new__(cls, box: GitSandbox, capsys: pytest.CaptureFixture[str]) -> Self:
        self = super().__new__(cls)
        self._box = box
        self._capsys = capsys
        return self

    @property
    def root(self) -> Path:
        """Return the repository root."""
        return self._box.root

    def source(self, count: int) -> None:
        """Make the package hold ``count`` suppressions."""
        self._box.write("pkg/a.py", _source(count))

    def publish(self) -> str:
        """Commit the tree and point ``origin/main`` at it."""
        sha = self._box.commit("main")
        self._box.run_git("update-ref", "refs/remotes/origin/main", sha)
        return sha

    def write(self, relpath: str, text: str) -> None:
        """Write an uncommitted file."""
        self._box.write(relpath, text)

    def run(self, verb: str, *argv: str, target: str = "pkg") -> Ran:
        """Run ``suppressions VERB TARGET ARGV``."""
        self._capsys.readouterr()
        code = main(["suppressions", verb, target, *argv])
        return Ran(code, self._capsys.readouterr().out)

    def stale(self, recorded: int, actual: int) -> None:
        """Publish a base holding ``actual`` under a baseline of ``recorded``."""
        self.source(recorded)
        assert self.run("update").code == 0
        self.source(actual)
        self.publish()

    def state(self) -> dict[str, str]:
        """Return every state file's text."""
        directory = self.root / _STATE
        return {p.name: p.read_text() for p in sorted(directory.glob("*.json*"))}

    def recorded(self) -> int:
        """Return the baseline's total."""
        return int(json.loads(self.state()["suppression-baseline.json"])["total"])

    def audit(self) -> list[dict[str, object]]:
        """Return the audit log's entries."""
        lines = self.state()["suppression-audit.jsonl"].splitlines()
        return [json.loads(line) for line in lines]


@pytest.fixture
def project(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Project:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.chdir(git_sandbox.root)
    return Project(git_sandbox, capsys)


def test_update_records_a_total_check_accepts_over_a_stale_baseline(
    project: Project,
) -> None:
    project.stale(3, 4)
    assert project.run("check").code == 0
    assert project.run("update").code == 0
    assert project.recorded() == 4
    assert project.audit()[-1]["total"] == 4


def test_update_refuses_a_total_above_the_base_and_says_what_check_says(
    project: Project,
) -> None:
    project.stale(3, 4)
    project.source(5)
    before = project.state()
    checked = project.run("check")
    assert "suppression count increased by 1" in checked.out
    assert project.run("update") == checked
    assert checked.code == 1
    assert project.state() == before


def test_update_writes_a_lower_total(project: Project) -> None:
    project.stale(3, 4)
    project.source(2)
    assert project.run("update").code == 0
    assert project.recorded() == 2


def test_update_judges_against_the_named_base(project: Project) -> None:
    project.stale(1, 2)
    project.source(3)
    later = project.publish()
    assert project.run("update", "--base-ref", "HEAD~1").code == 1
    assert project.recorded() == 1
    assert project.run("update", "--base-ref", later).code == 0
    assert project.recorded() == 3


def test_update_honours_the_waiver_check_honours(project: Project) -> None:
    project.stale(1, 1)
    project.source(2)
    assert project.run("relax", "--file", "pkg/a.py", "--justify", "why").code == 0
    assert project.run("check").code == 0
    assert project.run("update").code == 0
    assert project.recorded() == 2


def test_first_adoption_bootstraps_without_origin_main(project: Project) -> None:
    project.source(2)
    assert project.run("update").code == 0
    assert project.recorded() == 2


def test_update_without_a_base_scan_refuses_a_rise_over_the_baseline(
    project: Project,
) -> None:
    project.stale(1, 1)
    for n in range(5):
        project.write(f"new/m{n}.py", "x = 0  # noqa\n")
    before = project.state()
    refused = project.run("update", target="new")
    assert refused.code == 1
    assert refused.out.startswith(
        "FAIL: no source tree at the base to compare with; refusing to raise "
        "the suppression baseline (1 -> 5)."
    )
    assert "suppressions rebaseline" in refused.out
    assert "bootstrap" not in refused.out
    assert project.state() == before


def test_update_without_a_base_scan_writes_a_lower_total_and_says_why(
    project: Project,
) -> None:
    project.stale(3, 3)
    project.write("new/a.py", "x = 0  # noqa\n")
    ran = project.run("update", target="new")
    assert ran.code == 0
    assert "Nothing at the base to compare with; the total did not rise" in ran.out
    assert project.recorded() == 1
    assert set(project.audit()[-1]) == {"ts", "total", "by_category"}


def test_first_adoption_reports_why_it_wrote(project: Project) -> None:
    project.source(2)
    assert "first-adoption bootstrap pass" in project.run("update").out
    assert set(project.audit()[-1]) == {"ts", "total", "by_category"}


def test_update_judges_the_base_when_the_baseline_file_is_gone(
    project: Project,
) -> None:
    project.stale(1, 1)
    (project.root / _STATE / "suppression-baseline.json").unlink()
    project.source(2)
    before = project.state()
    checked = project.run("check")
    assert checked.code == 1
    assert project.run("update") == checked
    assert project.state() == before


def test_first_adoption_over_a_published_base_writes_what_check_accepts(
    project: Project,
) -> None:
    project.source(1)
    project.publish()
    project.source(2)
    assert project.run("update").code == 1
    assert not (project.root / _STATE / "suppression-baseline.json").exists()
    project.source(1)
    assert project.run("update").code == 0
    assert project.recorded() == 1


@pytest.mark.parametrize(
    "flags", [(), ("--base-ref", "0" * 40), ("--base-ref", "no-such-branch")]
)
def test_update_refuses_an_unresolved_base_and_writes_nothing(
    project: Project, flags: tuple[str, ...]
) -> None:
    project.source(2)
    assert project.run("update").code == 0  # no origin/main yet
    project.source(1)
    before = project.state()
    refused = project.run("update", *flags)
    assert refused.code == 1
    assert "cannot resolve" in refused.out
    assert project.state() == before


def test_update_requiring_a_base_does_not_bootstrap(project: Project) -> None:
    project.source(1)
    assert project.run("update", "--require-base").code == 1
    assert not (project.root / _STATE / "suppression-baseline.json").exists()


def test_update_refuses_a_base_that_predates_the_source_tree(project: Project) -> None:
    (project.root / "README.md").write_text("placeholder\n")
    first = project.publish()
    project.source(1)
    assert project.run("update").code == 0
    project.publish()
    project.source(0)
    before = project.state()
    refused = project.run("update", "--base-ref", first)
    assert refused.code == 1
    assert "predates" in refused.out
    assert project.state() == before


@pytest.mark.parametrize("count", [3, 2], ids=["equal", "lower"])
def test_a_repeat_update_without_a_base_scan_is_not_called_first_adoption(
    project: Project, count: int
) -> None:
    project.stale(3, 3)
    for n in range(count):
        project.write(f"new/m{n}.py", "x = 0  # noqa\n")
    ran = project.run("update", target="new")
    assert ran.code == 0
    assert "Nothing at the base to compare with; the total did not rise" in ran.out
    assert "first-adoption" not in ran.out
    assert "bootstrap" not in ran.out
