"""A design finding a repository recorded as reviewed and left on purpose."""

from __future__ import annotations

import json

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.application.goalguard import BaseGoals, guard_goal
from oo_ratchet.core.domain.goalspec import GoalSpec
from oo_ratchet.core.domain.reviewed import ReviewedError, Reviews, Seen
from tests.goal.test_goal_design import BAG as BAG_SOURCE
from tests.goal.test_goal_design import LAYERS, DesignRunner
from tests.layers_repo import LayersRepo

ADVISORY = "[tool.oo-ratchet.goal.design-advisory]\nallow = 0\n"
REASON = "the two functions are the command table's entries"


CLI = "src/app/cli.py"


def reviewed(rule: str, path: str, symbol: str, reason: str = REASON) -> str:
    """Return one ``reviewed`` record of the advisory target as TOML."""
    return (
        "[[tool.oo-ratchet.goal.design-advisory.reviewed]]\n"
        f'rule = "{rule}"\npath = "{path}"\nsymbol = "{symbol}"\n'
        f'reason = "{reason}"\n'
    )


BAG = reviewed("stateless-function-bag", CLI, "Bag")
CLUMPS = (
    "def one(host: str, port: int, user: str, mode: str) -> None: ...\n"
    "def two(host: str, port: int, user: str, mode: str) -> None: ...\n"
    "def six(title: str, body: str, footer: str, color: str) -> None: ...\n"
    "def ten(title: str, body: str, footer: str, color: str) -> None: ...\n"
    "def big(\n    host: str, port: int, user: str, mode: str,\n"
    "    title: str, body: str, footer: str, color: str,\n) -> None: ...\n"
)
ONLY_CLUMPS = (
    '[tool.oo-ratchet.goal.design-advisory]\nallow = 0\nrules = ["data-clump"]\n'
)


@pytest.fixture
def goal(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> DesignRunner:
    """Return a runner whose package has one advisory finding: ``Bag`` in cli."""
    return DesignRunner(repo, capsys)


class TestARecordedFindingIsNotCounted:
    def test_without_a_record_the_target_is_not_met(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + LAYERS)
        _, out, _ = goal.show()
        assert "NOT MET" in out

    def test_the_recorded_finding_leaves_the_count(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + BAG + LAYERS)
        code, out, err = goal.show()
        assert (code, err) == (0, "")
        assert "design-advisory check has 0 gaps, 0 allowed" in out

    def test_the_report_says_how_many_are_recorded(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + BAG + LAYERS)
        _, out, _ = goal.show()
        text = " ".join(out.split())
        assert "1 design finding is recorded as reviewed and is not counted" in text

    def test_the_fix_list_does_not_rank_it(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + BAG + LAYERS)
        _, out, _ = goal.show("--all", "--json")
        document = json.loads(out)
        assert document["causes"] == []
        assert document["targets"][1]["reviewed"] == 1

    def test_no_record_prints_no_reviewed_line(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + LAYERS)
        _, out, _ = goal.show()
        assert "recorded as reviewed" not in out


class TestARecordMustBeTrue:
    def test_a_record_matching_no_finding_exits_2(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + reviewed("stateless-function-bag", CLI, "Gone"))
        code, _, err = goal.show()
        assert code == 2
        assert "stateless-function-bag src/app/cli.py:Gone matches no finding" in err
        assert "remove it" in err

    def test_a_gate_capable_rule_is_refused(self, goal: DesignRunner) -> None:
        goal.target(
            ADVISORY + reviewed("stateless-single-method", "src/app/service.py", "Doer")
        )
        code, _, err = goal.show()
        assert code == 2
        assert "stateless-single-method" in err
        assert "design-advisory does not count" in err

    def test_a_tier_0_rule_is_refused(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + reviewed("domain-io", "src/app/kernel.py", "x"))
        code, _, err = goal.show()
        assert code == 2
        assert "domain-io" in err
        assert "always fixed" in err

    def test_an_unknown_rule_is_refused(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + reviewed("no-such-rule", CLI, "Bag"))
        code, _, err = goal.show()
        assert code == 2
        assert "no-such-rule" in err

    def test_an_empty_reason_is_refused(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + reviewed("stateless-function-bag", CLI, "Bag", " "))
        code, _, err = goal.show()
        assert code == 2
        assert "reason" in err

    def test_a_missing_key_is_refused(self, goal: DesignRunner) -> None:
        goal.target(
            ADVISORY + "[[tool.oo-ratchet.goal.design-advisory.reviewed]]\n"
            'rule = "stateless-function-bag"\npath = "src/app/cli.py"\nreason = "x"\n'
        )
        code, _, err = goal.show()
        assert code == 2
        assert "symbol" in err

    def test_an_unknown_key_is_refused(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + BAG + 'owner = "me"\n')
        code, _, err = goal.show()
        assert code == 2
        assert "owner" in err

    def test_the_same_finding_twice_is_refused(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + BAG + BAG)
        code, _, err = goal.show()
        assert code == 2
        assert "twice" in err

    def test_a_record_on_another_check_is_refused(self, goal: DesignRunner) -> None:
        goal.target(
            "[tool.oo-ratchet.goal.design]\nallow = 9\n"
            + BAG.replace("design-advisory", "design")
        )
        code, _, err = goal.show()
        assert code == 2
        assert "reviewed" in err


def _advisory(out: str) -> dict[str, int]:
    """Return the design-advisory target of a ``goal show --json`` document."""
    rows: dict[str, dict[str, int]] = {
        t["check"]: t for t in json.loads(out)["targets"]
    }
    return rows["design-advisory"]


class TestARecordNamesOneFindingOfOneFile:
    def test_a_record_does_not_hide_the_same_name_in_another_package(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        """``other/cli.py`` holds a ``Bag`` nobody reviewed: it is still counted."""
        repo.write("src/other/__init__.py", "")
        repo.write("src/other/cli.py", BAG_SOURCE)
        goal.target_alone(ADVISORY + BAG)
        code, out, err = goal.show("--json", src=repo.root / "src" / "other")
        assert (code, err) == (0, "")
        assert _advisory(out)["count"] == 1

    def test_a_record_of_a_file_outside_the_scan_is_left_alone(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        repo.write("src/other/__init__.py", "")
        repo.write("src/other/tool.py", "X = 1\n")
        goal.target_alone(ADVISORY + BAG)
        code, out, err = goal.show(src=repo.root / "src" / "other")
        assert (code, err) == (0, "")
        assert "design-advisory check has 0 gaps" in out

    def test_a_record_of_a_file_that_is_gone_exits_2(self, goal: DesignRunner) -> None:
        gone = reviewed("stateless-function-bag", "src/app/gone.py", "Bag")
        goal.target(ADVISORY + gone + LAYERS)
        code, _, err = goal.show()
        assert code == 2
        assert "src/app/gone.py, which is no file of the project" in err

    @pytest.mark.parametrize(
        "path", ["src/app/../app/cli.py", "../outside.py"], ids=["dotted", "outside"]
    )
    def test_a_path_not_spelled_from_the_project_folder_exits_2(
        self, goal: DesignRunner, repo: LayersRepo, path: str
    ) -> None:
        """Such a path matches no scanned file, so its record was never checked."""
        (repo.root.parent / "outside.py").write_text("X = 1\n")
        goal.target(ADVISORY + reviewed("stateless-function-bag", path, "Bag") + LAYERS)
        code, _, err = goal.show()
        assert code == 2
        assert "which is no file of the project" in err

    def test_a_record_with_detail_and_one_without_are_the_same_record(
        self, goal: DesignRunner
    ) -> None:
        goal.target(ADVISORY + BAG + BAG + 'detail = "anything"\n' + LAYERS)
        code, _, err = goal.show()
        assert code == 2
        assert "is recorded twice" in err

    def test_a_record_naming_two_findings_exits_2_and_lists_them(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        """``big`` shares two different sets of names: one record cannot mean both."""
        repo.edit("cli", CLUMPS)
        goal.target(ONLY_CLUMPS + reviewed("data-clump", CLI, "big") + LAYERS)
        code, _, err = goal.show()
        assert code == 2
        assert "matches 2 findings; add detail to name one of" in err
        assert "'host, mode, port, user'" in err
        assert "'body, color, footer, title'" in err

    def test_detail_names_one_of_them_and_the_other_is_still_counted(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        repo.edit("cli", CLUMPS)
        record = (
            reviewed("data-clump", CLI, "big") + 'detail = "host, mode, port, user"\n'
        )
        goal.target(ONLY_CLUMPS + LAYERS)
        _, before, _ = goal.show("--json")
        goal.target(ONLY_CLUMPS + record + LAYERS)
        code, after, err = goal.show("--json")
        assert (code, err) == (0, "")
        assert _advisory(before)["count"] - _advisory(after)["count"] == 1


class _Base(BaseGoals):
    """A merge base that declared ``spec``."""

    _spec: GoalSpec

    def __new__(cls, spec: GoalSpec) -> _Base:
        self = super().__new__(cls)
        self._spec = spec
        return self

    def at(self, ref: str) -> tuple[str, GoalSpec | None]:
        return (ref.ljust(40, "a"), self._spec)


def _spec(advisory: dict[str, object]) -> GoalSpec:
    return GoalSpec.from_table({"design-advisory": advisory})


RECORD = {
    "rule": "stateless-function-bag",
    "path": CLI,
    "symbol": "Bag",
    "reason": REASON,
}


class TestTheGuardSeesANewRecord:
    def test_a_record_added_since_the_base_is_a_warning(self) -> None:
        before = _spec({"allow": 0})
        now = _spec({"allow": 0, "reviewed": [RECORD]})
        warnings = guard_goal(_Base(before), "main", now).warnings()
        assert len(warnings) == 1
        assert "reviewed grew" in warnings[0]
        assert (
            "design-advisory (stateless-function-bag src/app/cli.py:Bag)" in warnings[0]
        )

    def test_a_record_removed_is_no_warning(self) -> None:
        before = _spec({"allow": 0, "reviewed": [RECORD]})
        now = _spec({"allow": 0})
        assert guard_goal(_Base(before), "main", now).warnings() == []


class TestAnotherCommitsTree:
    def test_a_record_for_a_finding_the_base_lacks_does_not_stop_the_summary(
        self, goal: DesignRunner, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The base tree has no ``Bag`` yet; the head adds it with its record."""
        repo.edit("cli", "X = 1\n")
        goal.target(ADVISORY + LAYERS)
        base = repo.commit()
        repo.edit("cli", BAG_SOURCE)
        goal.target(ADVISORY + BAG + LAYERS)
        repo.commit()
        capsys.readouterr()
        code = dispatch(
            ["goal", "summary", str(repo.root / "src" / "app"), "--since", base]
        )
        captured = capsys.readouterr()
        assert (code, captured.err) == (0, "")


class TestARecordCopiedFromThePrintedDetail:
    """What follows ``;`` in a detail is a measure and names nothing (PL-2575)."""

    PRINTED = "alone in its module, and only bill uses it"
    KEY = ("misplaced-class", "src/app/rate.py", "Rate")

    @pytest.mark.parametrize(
        "detail",
        [PRINTED, PRINTED + "; together they are 16 code lines, limit 400"],
        ids=["short", "printed"],
    )
    def test_a_measured_detail_names_the_finding(self, detail: str) -> None:
        record = dict(zip(("rule", "path", "symbol"), self.KEY, strict=True))
        reviews = Reviews.parse(
            [{**record, "reason": REASON, "detail": detail}],
            frozenset({"misplaced-class"}),
        )
        found = [Seen(self.KEY, self.PRINTED)]
        assert reviews.fault(found, frozenset({self.KEY[1]})) is None
        assert reviews.covers(found[0])

    @pytest.mark.parametrize(
        "suffix", ["", "; Settings holds them"], ids=["short", "printed"]
    )
    def test_a_data_clump_record_may_hold_its_suffix(
        self, goal: DesignRunner, repo: LayersRepo, suffix: str
    ) -> None:
        repo.edit("cli", CLUMPS)
        record = reviewed("data-clump", CLI, "big")
        detail = f'detail = "host, mode, port, user{suffix}"\n'
        goal.target(ONLY_CLUMPS + record + detail + LAYERS)
        code, out, err = goal.show()
        assert (code, err) == (0, "")
        assert "1 design finding is recorded" in " ".join(out.split())

    def test_two_records_that_differ_only_after_the_semicolon_are_twins(self) -> None:
        record = dict(zip(("rule", "path", "symbol"), self.KEY, strict=True))
        both = [
            {**record, "reason": REASON, "detail": self.PRINTED + tail}
            for tail in ("", "; together they are 16 code lines, limit 400")
        ]
        with pytest.raises(ReviewedError, match="is recorded twice"):
            Reviews.parse(both, frozenset({"misplaced-class"}))

    def test_writing_out_the_printed_detail_adds_no_record(self) -> None:
        record = dict(zip(("rule", "path", "symbol"), self.KEY, strict=True))
        short, full = (
            Reviews.parse(
                [{**record, "reason": REASON, "detail": self.PRINTED + tail}],
                frozenset({"misplaced-class"}),
            )
            for tail in ("", "; together they are 16 code lines, limit 400")
        )
        assert full.added_since(short) == ()
