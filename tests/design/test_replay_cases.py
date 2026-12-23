"""Real classes from this repository's history, scanned at the commit holding them."""

from __future__ import annotations

import io
import json
import re
import subprocess
import tarfile
import tomllib
from pathlib import Path
from typing import TypedDict, cast

import pytest

from tests.design_runs import design_json
from tests.programs import program

pytestmark = pytest.mark.slow

REPO = Path(__file__).resolve().parents[2]
CASES_FILE = REPO / "evals" / "replay" / "cases.toml"
PACKAGE = "src/oo_ratchet"
LABELS = {"sub-scale", "sound", "disputed"}

# Sub-scale classes the design scan does not report yet (PL-2444). Each runs as
# a strict expected failure: a rule that starts reporting one must remove it here.
UNREPORTED = {
    "_Settings",
    "ModuleCouplingMetrics",
    "ClassRules",
    "GoalCheck",
    "DesignInput",
}


class Case(TypedDict):
    tree: str
    path: str
    symbol: str
    label: str
    shape: str
    why: str


class Catalogue(TypedDict):
    case: list[Case]


def _cases() -> list[Case]:
    doc = cast("Catalogue", tomllib.loads(CASES_FILE.read_text()))
    return doc["case"]


CASES = _cases()


def _labelled(label: str) -> list[Case]:
    return [case for case in CASES if case["label"] == label]


def _name(case: Case) -> str:
    return f"{case['symbol']}@{case['tree']}"


class Tree:
    """One commit's package, checked out into a repository of its own."""

    def __init__(self, root: Path, findings: set[tuple[str, str]]) -> None:
        self._root = root
        self._findings = findings

    def source(self, case: Case) -> str:
        return (self._root / PACKAGE / case["path"]).read_text()

    def rules_on(self, case: Case) -> set[str]:
        """Return the rules reported on the case's class, nested or not."""
        wanted = case["path"] + ":" + case["symbol"]
        return {rule for rule, key in self._findings if key == wanted}


def _checkout(commit: str, scratch: Path) -> Tree:
    """Scan ``commit``'s package in ``scratch``, away from this checkout's config."""
    archive = subprocess.run(
        [program("git"), "archive", "--format=tar", commit, PACKAGE, "pyproject.toml"],
        cwd=REPO,
        capture_output=True,
        check=True,
    )
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(scratch, filter="data")
    subprocess.run([program("git"), "init", "-q"], cwd=scratch, check=True)
    package = scratch / PACKAGE
    doc = json.loads(design_json(package))
    assert doc["skipped"] == []
    findings = {
        (
            row["rule"],
            Path(row["path"]).relative_to(package).as_posix()
            + ":"
            + row["symbol"].rsplit(".", 1)[-1],
        )
        for row in doc["findings"]
    }
    return Tree(scratch, findings)


@pytest.fixture(scope="module")
def trees(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Tree]:
    return {
        commit: _checkout(commit, tmp_path_factory.mktemp(f"replay-{commit}"))
        for commit in sorted({case["tree"] for case in CASES})
    }


def test_every_case_is_labelled_and_unique() -> None:
    assert {case["label"] for case in CASES} <= LABELS
    assert all(case["shape"] and case["why"] for case in CASES)
    keys = [(case["tree"], case["path"], case["symbol"]) for case in CASES]
    assert len(keys) == len(set(keys))
    assert {case["symbol"] for case in _labelled("sub-scale")} >= UNREPORTED


@pytest.mark.parametrize("case", CASES, ids=_name)
def test_the_class_exists_at_its_commit(case: Case, trees: dict[str, Tree]) -> None:
    source = trees[case["tree"]].source(case)
    assert re.search(rf"^\s*class {re.escape(case['symbol'])}\b", source, re.MULTILINE)


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            case,
            id=_name(case),
            marks=pytest.mark.xfail(
                strict=True,
                raises=AssertionError,
                reason="PL-2444: no design rule reports this shape yet",
            )
            if case["symbol"] in UNREPORTED
            else (),
        )
        for case in _labelled("sub-scale")
    ],
)
def test_a_sub_scale_class_is_reported(case: Case, trees: dict[str, Tree]) -> None:
    assert trees[case["tree"]].rules_on(case), case["shape"]


@pytest.mark.parametrize("case", _labelled("sound"), ids=_name)
def test_a_sound_class_is_not_reported(case: Case, trees: dict[str, Tree]) -> None:
    assert trees[case["tree"]].rules_on(case) == set(), case["shape"]
