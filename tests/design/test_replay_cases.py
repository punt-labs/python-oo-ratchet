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

# Sub-scale classes the design scan does not report yet (PL-2444): none. One
# listed here runs as a strict expected failure, and a rule that starts
# reporting it must remove it.
UNREPORTED: set[str] = set()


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


class Finding(TypedDict):
    rule: str
    path: str
    symbol: str


def rules_on(findings: list[Finding], path: str, symbol: str) -> set[str]:
    """Return the rules reported on class ``symbol`` of ``path``.

    ``symbol`` is the class's dotted path from the module: ``Class`` or
    ``Outer.Inner``. A finding on the class, on one of its methods or on a
    class nested in it is on the class. A method's own name matches nothing.
    """
    return {
        row["rule"]
        for row in findings
        if row["path"] == path
        and (row["symbol"] == symbol or row["symbol"].startswith(symbol + "."))
    }


class Tree:
    """One commit's package, checked out into a repository of its own."""

    def __init__(self, root: Path, findings: list[Finding]) -> None:
        self._root = root
        self._findings = findings

    def source(self, case: Case) -> str:
        return (self._root / PACKAGE / case["path"]).read_text()

    def rules_on(self, case: Case) -> set[str]:
        return rules_on(self._findings, case["path"], case["symbol"])


def _checkout(commit: str, scratch: Path) -> Tree:
    """Scan ``commit``'s package in ``scratch``, away from this checkout's config."""
    archive = subprocess.run(
        [program("git"), "archive", "--format=tar", commit, PACKAGE, "pyproject.toml"],
        cwd=REPO,
        capture_output=True,
        check=False,
    )
    if archive.returncode:
        pytest.fail(
            f"git cannot read commit {commit}: {archive.stderr.decode().strip()}. "
            "The replay cases need the repository's full history."
        )
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(scratch, filter="data")
    subprocess.run([program("git"), "init", "-q"], cwd=scratch, check=True)
    package = scratch / PACKAGE
    doc = json.loads(design_json(package))
    assert doc["skipped"] == []
    findings = [
        Finding(
            rule=row["rule"],
            path=Path(row["path"]).relative_to(package).as_posix(),
            symbol=row["symbol"],
        )
        for row in doc["findings"]
    ]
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


ROWS = [
    Finding(rule="anemic", path="a.py", symbol="Loan"),
    Finding(rule="feature-envy", path="a.py", symbol="Loan.fee"),
    Finding(rule="size-cap", path="a.py", symbol="Outer.Inner"),
    Finding(rule="layer-import", path="a.py", symbol="<module>"),
    Finding(rule="anemic", path="b.py", symbol="Loan"),
]


@pytest.mark.parametrize(
    ("path", "symbol", "rules"),
    [
        ("a.py", "Loan", {"anemic", "feature-envy"}),
        ("a.py", "Outer.Inner", {"size-cap"}),
        ("a.py", "Outer", {"size-cap"}),
        ("a.py", "Inner", set()),
        ("b.py", "Loan", {"anemic"}),
        ("a.py", "Loa", set()),
        ("a.py", "fee", set()),
        ("c.py", "Loan", set()),
    ],
)
def test_a_finding_on_a_class_or_its_members_is_matched(
    path: str, symbol: str, rules: set[str]
) -> None:
    assert rules_on(ROWS, path, symbol) == rules


def test_a_real_scan_finding_is_matched() -> None:
    """The scanner's own output for a known bad class reaches ``rules_on``."""
    package = REPO / "evals" / "design" / "anemic" / "bad" / "loans"
    doc = json.loads(design_json(package))
    rows = [
        Finding(
            rule=row["rule"],
            path=Path(row["path"]).relative_to(package).as_posix(),
            symbol=row["symbol"],
        )
        for row in doc["findings"]
    ]
    assert rules_on(rows, "loan.py", "Loan") == {"envied-data"}
    assert rules_on(rows, "loan.py", "LoanView") == {"getter-heavy"}
    found = rules_on(rows, "service.py", "LoanService")
    assert found == {"feature-envy", "hollow-class"}
    assert rules_on(rows, "service.py", "fee") == set()


def test_an_unreadable_commit_fails_with_gits_reason(tmp_path: Path) -> None:
    with pytest.raises(pytest.fail.Exception, match="git cannot read commit 0000000"):
        _checkout("0000000", tmp_path)


PLACE = {"misplaced-class", "too-visible"}
"""The rules on where a class is and who sees it; the labels say if it is sound."""


@pytest.mark.parametrize("case", CASES, ids=_name)
def test_the_class_exists_at_its_commit(case: Case, trees: dict[str, Tree]) -> None:
    source = trees[case["tree"]].source(case)
    name = re.escape(case["symbol"].rsplit(".", 1)[-1])
    assert re.search(rf"^\s*class {name}\b", source, re.MULTILINE)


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
    assert trees[case["tree"]].rules_on(case) - PLACE, case["shape"]


@pytest.mark.parametrize("case", _labelled("sound"), ids=_name)
def test_a_sound_class_is_not_reported(case: Case, trees: dict[str, Tree]) -> None:
    assert trees[case["tree"]].rules_on(case) <= PLACE, case["shape"]
