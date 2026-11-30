"""What `oo-ratchet doctor` reports: one result per check, and the diagnosis."""

from __future__ import annotations

from oo_ratchet.doctor.results import CheckResult, Diagnosis, Status


def _diagnosis(*statuses: Status) -> Diagnosis:
    return Diagnosis(
        CheckResult(f"check{i}", status, f"detail{i}")
        for i, status in enumerate(statuses)
    )


def test_a_diagnosis_with_only_passes_and_warnings_is_ok() -> None:
    assert _diagnosis(Status.OK, Status.WARN, Status.OK).ok


def test_one_failure_makes_the_diagnosis_fail() -> None:
    assert not _diagnosis(Status.OK, Status.FAIL, Status.WARN).ok


def test_an_empty_diagnosis_is_ok() -> None:
    assert Diagnosis([]).ok


def test_each_check_is_one_line_with_its_mark_name_and_detail() -> None:
    lines = _diagnosis(Status.OK, Status.WARN, Status.FAIL).lines()
    assert lines == [
        "  ok    check0: detail0",
        "  warn  check1: detail1",
        "  FAIL  check2: detail2",
    ]


def test_a_check_with_no_detail_prints_only_its_name() -> None:
    line = Diagnosis([CheckResult("git", Status.OK)]).lines()[0]
    assert line == "  ok    git"


def test_the_json_form_names_every_check_and_the_verdict() -> None:
    assert _diagnosis(Status.OK, Status.FAIL).as_json() == {
        "ok": False,
        "checks": [
            {"name": "check0", "status": "pass", "detail": "detail0"},
            {"name": "check1", "status": "fail", "detail": "detail1"},
        ],
    }
