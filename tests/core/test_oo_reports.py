"""The lines the OO gate prints for each verdict, word for word."""

from __future__ import annotations

from pathlib import Path

from oo_ratchet.core.adapters.oocli import HEADER, OoCli
from oo_ratchet.core.domain.verdicts import (
    Failure,
    FileReview,
    MetricRow,
    Review,
    Verdict,
)

CLI = OoCli(Path("base.json"))
ROW = MetricRow("a.py", "module_size", "1.000", "2.000", "+1.000", "REGRESSED")


def test_check_prints_each_row_then_each_failure() -> None:
    review = Review((FileReview("a.py", rows=(ROW,)),))
    failures = (
        Failure("regression", ("a.py: module_size",)),
        Failure("stale-row", ("a.py", "b.py")),
        Failure("missing-row", ("c.py",)),
    )
    assert OoCli.check(Verdict(failures, review=review)) == [
        HEADER,
        "-" * 108,
        (
            f"{'a.py':<40} {'module_size':<26} {'1.000':>10} "
            f"{'2.000':>10} {'+1.000':>8} {'REGRESSED':>10}"
        ),
        "FAIL: regression detected",
        "  a.py: module_size",
        "FAIL: baseline out of date -- run make update-oo: a.py, b.py",
        "FAIL: touched file(s) not in baseline -- run make update-oo: c.py",
    ]


def test_check_says_so_when_no_metric_changed() -> None:
    verdict = Verdict(note="fine", review=Review(()))
    lines = OoCli.check(verdict)
    assert lines[2:] == ["  (all metrics unchanged)", "PASS: fine"]


def test_check_without_a_review_prints_the_bootstrap_note() -> None:
    lines = OoCli.check(Verdict.ok("no Python files touched"))
    assert lines == ["No Python files touched -- trivial pass"]


def test_update_that_was_refused_writes_nothing() -> None:
    """A regression beside a refusal is not reported: nothing was updated."""
    failures = (Failure("regression", ("a.py: m",)), Failure("parse-error", ("b.py",)))
    assert CLI.update(Verdict(failures)) == ["FAIL: parse-error", "  b.py"]


def test_update_names_the_ref_it_cannot_resolve() -> None:
    (line,) = CLI.update(Verdict.refused(Failure("base-ref-stale", ("v9",))))
    assert line.startswith("FAIL: cannot resolve --base-ref v9 with an in-tree")


def test_update_reports_what_it_wrote_and_the_files_it_held_back() -> None:
    regressed = Failure("regression", ("a.py: m", "a.py: n", "b.py: m"))
    verdict = Verdict((regressed,), improved=2, removed=("x.py",), written=("c.py",))
    assert CLI.update(verdict) == [
        "\nBaseline updated: base.json",
        "  files improved: 2",
        "  files removed:  1",
        "  REFUSED (2 files):",
        "    a.py: m regressed",
        "    a.py: n regressed",
        "    b.py: m regressed",
        "  backfilled: c.py",
    ]


def test_bless_lists_the_files_it_wrote() -> None:
    assert OoCli.bless(Verdict(written=("a.py",)), "why") == [
        "\nBaseline blessed for 1 file(s) (reason: why):",
        "  files:",
        "    a.py",
    ]


def test_bless_that_was_refused_lists_the_reasons() -> None:
    verdict = Verdict.refused(Failure("refused", ("a.py: m", "b.py: n")))
    assert OoCli.bless(verdict, "why") == [
        "\nBaseline blessed for 0 file(s) (reason: why):",
        "  (none)",
        "  REFUSED (2 file(s), nothing written):",
        "    a.py: m",
        "    b.py: n",
    ]


def test_bless_with_any_other_failure_reports_only_failures() -> None:
    verdict = Verdict((Failure("refused", ("a.py",)), Failure("blank-reason")))
    assert OoCli.bless(verdict, "") == [
        "FAIL: refused",
        "FAIL: rebaseline --file requires a non-blank --reason",
    ]


def test_rebaseline_reports_a_reset_or_every_refusal() -> None:
    assert CLI.rebaseline(Verdict(written=("a.py", "b.py"))) == [
        "\nBaseline reset: base.json",
        "  files scored: 2",
    ]
    kept = Verdict(written=("a.py",), kept=("svc/b.py", "svc/c.py"))
    assert CLI.rebaseline(kept) == [
        "\nBaseline reset: base.json",
        "  files scored: 1",
        "  2 row(s) outside this source kept",
    ]
    failures = (Failure("blank-reason"), Failure("base-unresolvable"))
    assert CLI.rebaseline(Verdict(failures)) == [
        "FAIL: rebaseline needs a non-blank --reason once a baseline exists",
        "FAIL: base ref unresolvable and --require-base is set",
    ]
