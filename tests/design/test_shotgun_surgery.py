"""Files that change together, and the co-change counts of a misplaced class."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from tests.conftest import GitSandbox
from tests.history_repo import HistoryRepo

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.slow

THREE = ("pkg/bill.py", "pkg/rate.py", "pkg/tax.py")
RATE = """\
class Rate:
    def __new__(cls, percent):
        self = super().__new__(cls)
        self._percent = percent
        return self

    def of(self, amount):
        return amount * self._percent // 100

    def is_free(self):
        return self._percent == 0
"""
BILL = "from .rate import Rate\n\n\ndef bill(amount):\n    return Rate(5).of(amount)\n"


class Listing:
    """Run ``design list --json`` over ``pkg`` and keep the rows of one rule."""

    _capsys: pytest.CaptureFixture[str]
    history: HistoryRepo

    def __new__(cls, root: Path, capsys: pytest.CaptureFixture[str]) -> Listing:
        """Drive a fresh repository at ``root``."""
        self = super().__new__(cls)
        self._capsys = capsys
        self.history = HistoryRepo(GitSandbox(root))
        return self

    def details(self, rule: str = "shotgun-surgery") -> list[str]:
        """Return the detail of each finding of ``rule``."""
        assert main(["design", "list", str(self.history.root / "pkg"), "--json"]) == 0
        rows = json.loads(self._capsys.readouterr().out)["findings"]
        return [row["detail"] for row in rows if row["rule"] == rule]


@pytest.fixture
def listing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Listing:
    return Listing(tmp_path, capsys)


def test_three_files_that_change_together_are_one_finding(listing: Listing) -> None:
    listing.history.pad()
    listing.history.change(*THREE, times=9)
    listing.history.change("pkg/bill.py", times=2)
    assert listing.details() == [
        "with rate and tax, changed together in 9 of 11 commits"
    ]


def test_two_files_are_not_reported(listing: Listing) -> None:
    listing.history.pad()
    listing.history.change(*THREE[:2], times=9)
    assert listing.details() == []


@pytest.mark.parametrize(("alone", "found"), [(7, 1), (8, 0)])
def test_the_files_must_change_together_in_most_commits(
    listing: Listing, alone: int, found: int
) -> None:
    listing.history.pad()
    listing.history.change(*THREE, times=9)
    listing.history.change("pkg/bill.py", times=alone)
    listing.history.change("pkg/tax.py", times=1)
    assert len(listing.details()) == found


@pytest.mark.parametrize(("times", "found"), [(3, 0), (4, 1)])
def test_a_handful_of_shared_commits_is_no_pattern(
    listing: Listing, times: int, found: int
) -> None:
    listing.history.pad()
    listing.history.change(*THREE, times=times)
    assert len(listing.details()) == found


@pytest.mark.parametrize("test_file", ["pkg/test_rate.py", "pkg/rate_test.py"])
def test_a_module_and_its_own_test_file_are_one_file(
    listing: Listing, test_file: str
) -> None:
    listing.history.pad()
    listing.history.change("pkg/bill.py", "pkg/rate.py", test_file, times=9)
    assert listing.details() == []


def test_state_files_are_not_counted(listing: Listing) -> None:
    listing.history.pad()
    state = "pkg/.punt-labs/oo-ratchet/state.py"
    listing.history.change("pkg/bill.py", "pkg/rate.py", state, times=9)
    assert listing.details() == []


def test_a_short_history_is_no_evidence(listing: Listing) -> None:
    listing.history.change(*THREE, times=19)
    assert listing.details() == []


def test_a_misplaced_class_says_how_often_the_two_files_changed_together(
    listing: Listing,
) -> None:
    listing.history.pad()
    write_misplaced(listing.history)
    listing.history.change("pkg/rate.py", "pkg/bill.py", times=6)
    listing.history.change("pkg/bill.py")
    (detail,) = listing.details("misplaced-class")
    assert detail.endswith("; the two files changed together in 7 of 8 commits")


def test_a_misplaced_class_without_history_keeps_its_detail(listing: Listing) -> None:
    write_misplaced(listing.history)
    (detail,) = listing.details("misplaced-class")
    assert detail.endswith("code lines, limit 400")


def write_misplaced(history: HistoryRepo) -> None:
    """Commit ``Rate``, alone in its module and used by ``bill`` only."""
    for name, text in {"__init__": "", "rate": RATE, "bill": BILL}.items():
        path = history.root / "pkg" / f"{name}.py"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    history.change("notes.txt")


def plain_package(root: Path) -> Path:
    """Write a package with no repository around it."""
    package = root / "pkg"
    package.mkdir()
    (package / "model.py").write_text("LIMIT = 3\n")
    return package


def history_lines(home: Path) -> list[str]:
    """Return the diagnostic log's lines about history that was not read."""
    log = home / ".punt-labs" / "oo-ratchet" / "logs" / "oo-ratchet.log"
    return [ln for ln in log.read_text().splitlines() if "history not read" in ln]


def test_outside_a_repository_the_log_says_why_history_was_not_read(
    tmp_path_factory: pytest.TempPathFactory,
    private_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plain = tmp_path_factory.mktemp("plain")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(plain.parent))
    package = plain_package(plain)
    assert main(["design", "list", str(package)]) == 0
    (line,) = history_lines(private_home)
    assert "not in a git repository" in line


def test_without_git_the_list_still_runs_and_the_log_says_why(
    tmp_path_factory: pytest.TempPathFactory,
    private_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = plain_package(tmp_path_factory.mktemp("plain"))
    monkeypatch.setenv("PATH", str(tmp_path_factory.mktemp("nothing")))
    assert main(["design", "list", str(package)]) == 0
    (line,) = history_lines(private_home)
    assert "git is not installed" in line


def test_a_git_command_that_fails_in_a_repository_exits_2(
    listing: Listing,
) -> None:
    listing.history.pad()
    plain_package(listing.history.root)
    for stored in (listing.history.root / ".git" / "objects").glob("??/*"):
        stored.chmod(0o600)
        stored.write_bytes(b"broken")
    assert main(["design", "list", str(listing.history.root / "pkg")]) == 2


def test_an_own_test_edited_alone_counts_as_its_module(listing: Listing) -> None:
    listing.history.pad()
    listing.history.change(*THREE, times=5)
    listing.history.change("pkg/test_bill.py", times=10)
    assert listing.details() == []


def test_a_test_stands_for_its_module(listing: Listing) -> None:
    listing.history.pad()
    listing.history.change("pkg/bill.py")
    listing.history.change("pkg/test_bill.py", *THREE[1:], times=5)
    assert listing.details() == [
        "with rate and tax, changed together in 5 of 6 commits"
    ]


def test_a_checkout_under_a_punt_labs_folder_is_judged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / ".punt-labs" / "work"
    root.mkdir(parents=True)
    listing = Listing(root, capsys)
    listing.history.pad()
    listing.history.change(*THREE, times=5)
    assert len(listing.details()) == 1


@pytest.mark.parametrize("verb", ["diff", "check"])
def test_the_base_comparison_does_not_report_the_rule(
    listing: Listing, capsys: pytest.CaptureFixture[str], verb: str
) -> None:
    listing.history.pad()
    listing.history.change(*THREE, times=5)
    package = str(listing.history.root / "pkg")
    assert main(["design", verb, package, "--base-ref", "HEAD~1"]) == 0
    assert "shotgun" not in capsys.readouterr().out


def test_the_goal_does_not_count_the_rule(
    listing: Listing, capsys: pytest.CaptureFixture[str]
) -> None:
    listing.history.pad()
    listing.history.change(*THREE, times=5)
    listing.history.root.joinpath("pyproject.toml").write_text(
        "[tool.oo-ratchet.goal.design-advisory]\nallow = 0\n"
    )
    assert main(["goal", "show", str(listing.history.root / "pkg")]) == 0
    assert "shotgun" not in capsys.readouterr().out
