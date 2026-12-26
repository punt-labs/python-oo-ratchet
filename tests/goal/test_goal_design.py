"""``oo-ratchet goal show`` for the design and design-advisory targets."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.adapters.goalfixes import _GoalView
from oo_ratchet.core.domain.distance import Distance, Standing
from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.goalspec import Target
from oo_ratchet.core.domain.mode import Mode
from oo_ratchet.core.domain.standings import Standings
from oo_ratchet.design.shadow_keys import KeyChanges
from tests.layers_repo import PYPROJECT, LayersRepo

if TYPE_CHECKING:
    from pathlib import Path

DESIGN = "[tool.oo-ratchet.goal.design]\nallow = 0\n"
ADVISORY = "[tool.oo-ratchet.goal.design-advisory]\nallow = 0\n"
SINGLE = "class Doer:\n    def go(self) -> int:\n        return 1\n"
BAG = (
    "class Bag:\n    def a(self) -> int:\n        return 1\n\n"
    "    def b(self) -> int:\n        return 2\n"
)
LAYERS = '[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 0\n'
FIXED_KERNEL = "import app.kernel\n"


class DesignRunner:
    """Run ``goal show`` on a package that has one gate-capable finding
    (``stateless-single-method``) and one advisory finding
    (``stateless-function-bag``), under the sandbox layers table."""

    _repo: LayersRepo
    _out: pytest.CaptureFixture[str]

    def __new__(cls, repo: LayersRepo, out: pytest.CaptureFixture[str]) -> Self:
        self = super().__new__(cls)
        self._repo = repo
        self._out = out
        repo.edit("kernel", FIXED_KERNEL)
        repo.edit("service", SINGLE)
        repo.edit("cli", BAG)
        return self

    def target(self, goal_toml: str) -> None:
        """Write the pyproject with ``goal_toml`` appended."""
        self._repo.write("pyproject.toml", PYPROJECT + "\n" + goal_toml)

    def target_alone(self, goal_toml: str) -> None:
        """Write a pyproject holding only ``goal_toml``: no layers table."""
        self._repo.write("pyproject.toml", goal_toml)

    def show(self, *args: str, src: Path | None = None) -> tuple[int, str, str]:
        """Return the exit code, stdout and stderr of ``goal show``."""
        self._out.readouterr()
        where = src or self._repo.root / "src" / "app"
        code = dispatch(["goal", "show", str(where), *args])
        captured = self._out.readouterr()
        return code, captured.out, captured.err


@pytest.fixture
def goal(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> DesignRunner:
    """Return a runner over the sandbox repo with a design finding of each kind."""
    return DesignRunner(repo, capsys)


class TestTierZeroOwnership:
    def test_rules_own_the_tier_zero_set(self) -> None:
        assert {Rules.SIZE_CAP, Rules.LAYER_IMPORT, Rules.DOMAIN_IO} == Rules.TIER0

    def test_key_changes_reads_the_rules_set(self) -> None:
        assert KeyChanges.TIER0 is Rules.TIER0


class TestAdvisoryCanNeverEnforce:
    def test_enforce_on_design_advisory_is_config_error(
        self, goal: DesignRunner
    ) -> None:
        goal.target('[tool.oo-ratchet.goal.design-advisory]\nmode = "enforce"\n')
        code, out, err = goal.show()
        assert (code, out) == (2, "")
        assert "design-advisory" in err
        assert "enforce" in err

    def test_goal_level_enforce_leaves_design_advisory_in_advise(
        self, goal: DesignRunner
    ) -> None:
        goal.target('[tool.oo-ratchet.goal]\nmode = "enforce"\n' + ADVISORY)
        code, out, _ = goal.show()
        assert code == 0
        assert "NOT MET" in out
        assert "advisory" in out

    def test_explicit_advise_is_accepted(self, goal: DesignRunner) -> None:
        goal.target('[tool.oo-ratchet.goal.design-advisory]\nmode = "advise"\n')
        assert goal.show()[0] == 0


class TestDesignGauge:
    def test_design_counts_gate_capable_findings_by_tier(
        self, goal: DesignRunner
    ) -> None:
        goal.target('[tool.oo-ratchet.goal.design]\nmode = "enforce"\n' + LAYERS)
        code, out, _ = goal.show()
        assert code == 1
        assert "1 gap remains" in out
        assert "tier 1: 1" in out
        assert "design check has 1" in out

    def test_design_advisory_counts_the_other_rules(self, goal: DesignRunner) -> None:
        goal.target(ADVISORY + LAYERS)
        code, out, _ = goal.show()
        assert code == 0
        assert "design-advisory check has 1" in out

    def test_allowed_advisory_findings_are_reviewed_not_fixed(
        self, goal: DesignRunner
    ) -> None:
        """An advisory finding is a judgement call: the report says to review it."""
        goal.target("[tool.oo-ratchet.goal.design-advisory]\nallow = 1\n" + LAYERS)
        code, out, _ = goal.show()
        text = " ".join(out.split())
        assert code == 0
        assert "1 allowed advisory design finding remains. Review it:" in text
        assert "leave it when the code is right as it is" in text
        assert "allowed gap" not in text

    def test_the_fix_list_lets_an_advisory_finding_be_left(
        self, goal: DesignRunner
    ) -> None:
        """The ordered fix list must not contradict "review it"."""
        goal.target(ADVISORY + LAYERS)
        text = " ".join(goal.show()[1].split())
        assert "leave it: add a record to the reviewed list" in text

    def test_allowed_gaps_of_a_gated_check_are_still_fixed(
        self, goal: DesignRunner
    ) -> None:
        goal.target(
            "[tool.oo-ratchet.goal.design]\nallow = 1\n"
            "[tool.oo-ratchet.goal.design-advisory]\nallow = 1\n" + LAYERS
        )
        text = " ".join(goal.show()[1].split())
        assert "1 allowed gap remains. Fix it, then lower" in text
        assert "1 allowed advisory design finding remains. Review it:" in text

    def test_both_targets_sum_into_one_distance(self, goal: DesignRunner) -> None:
        goal.target(DESIGN + ADVISORY + LAYERS)
        _, out, _ = goal.show()
        assert "2 gaps remain" in out
        assert "design check has 1" in out
        assert "design-advisory check has 1" in out

    def test_met_target_beside_unmet_one_counts_only_the_excess(
        self, goal: DesignRunner
    ) -> None:
        goal.target(
            "[tool.oo-ratchet.goal.design]\nallow = 1\n"
            "[tool.oo-ratchet.goal.design-advisory]\nallow = 0\n" + LAYERS
        )
        code, out, _ = goal.show()
        assert code == 0
        assert "NOT MET. 1 gap remains" in out
        assert "tier 1: 1" in out
        assert "design check has 1 (1 allowed)" in out

    def test_allow_makes_design_met(self, goal: DesignRunner) -> None:
        goal.target('[tool.oo-ratchet.goal.design]\nmode = "enforce"\nallow = 1\n')
        code, out, _ = goal.show()
        assert code == 0
        assert "NOT MET" not in out

    def test_rules_key_narrows_what_counts(self, goal: DesignRunner) -> None:
        goal.target(
            '[tool.oo-ratchet.goal.design]\nmode = "enforce"\n'
            'rules = ["size-cap"]\n' + LAYERS
        )
        code, out, _ = goal.show()
        assert code == 0
        assert "NOT MET" not in out

    def test_design_counts_layer_imports_when_no_layers_target(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        repo.edit("kernel", "import app.service\n")
        goal.target(DESIGN + 'rules = ["layer-import"]\n')
        code, out, _ = goal.show()
        assert code == 0
        assert "1 gap remains" in out
        assert "tier 0: 1" in out

    def test_layers_target_hands_layer_rules_to_layers(
        self, goal: DesignRunner
    ) -> None:
        goal.target(DESIGN + 'rules = ["unlayered-module"]\n' + LAYERS)
        code, _, err = goal.show()
        assert code == 2
        assert "unlayered-module" in err
        assert "layers" in err

    def test_unparseable_file_exits_2_naming_it(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        repo.edit("broken", "def (:\n")
        goal.target(DESIGN + LAYERS)
        code, _, err = goal.show()
        assert code == 2
        assert "broken" in err


class TestBadDesignConfig:
    def test_unknown_rule_exits_2(self, goal: DesignRunner) -> None:
        goal.target(DESIGN + 'rules = ["no-such-rule"]\n')
        code, _, err = goal.show()
        assert code == 2
        assert "no-such-rule" in err

    def test_rule_in_two_targets_exits_2(self, goal: DesignRunner) -> None:
        goal.target(
            DESIGN + 'rules = ["tag-switch"]\n' + ADVISORY + 'rules = ["tag-switch"]\n'
        )
        code, _, err = goal.show()
        assert code == 2
        assert "tag-switch" in err

    def test_enforced_design_holding_an_advisory_rule_exits_2(
        self, goal: DesignRunner
    ) -> None:
        goal.target(
            '[tool.oo-ratchet.goal.design]\nmode = "enforce"\nrules = ["tag-switch"]\n'
        )
        code, _, err = goal.show()
        assert code == 2
        assert "tag-switch" in err

    def test_rules_must_be_a_list_of_strings(self, goal: DesignRunner) -> None:
        goal.target(DESIGN + "rules = 3\n")
        code, _, err = goal.show()
        assert code == 2
        assert "rules" in err

    def test_empty_rules_list_exits_2(self, goal: DesignRunner) -> None:
        goal.target(DESIGN + "rules = []\n")
        code, _, err = goal.show()
        assert code == 2
        assert "at least one rule" in err

    def test_rule_listed_once_in_design_is_not_also_in_default_advisory(
        self, goal: DesignRunner
    ) -> None:
        goal.target(DESIGN + 'rules = ["tag-switch"]\n' + ADVISORY + LAYERS)
        code, out, err = goal.show()
        assert code == 0, err
        assert "design-advisory check has 1" in out
        assert "design check has 0" in out

    def test_rules_key_is_refused_on_layers(self, goal: DesignRunner) -> None:
        goal.target(LAYERS + 'rules = ["size-cap"]\n')
        code, _, err = goal.show()
        assert code == 2
        assert "rules" in err


class TestJson:
    def test_targets_carry_count_and_excess_and_distance_uses_excess(
        self, goal: DesignRunner
    ) -> None:
        goal.target(
            "[tool.oo-ratchet.goal.design]\nallow = 1\n"
            "[tool.oo-ratchet.goal.design-advisory]\nallow = 0\n" + LAYERS
        )
        code, out, _ = goal.show("--json")
        body = json.loads(out)
        assert code == 0
        assert body["met"] is False
        assert body["distance"] == {"total": 1, "tiers": {"0": 0, "1": 1, "2": 0}}
        rows = {t["check"]: t for t in body["targets"]}
        assert rows["design"] == {
            "check": "design",
            "mode": "advise",
            "allow": 1,
            "count": 1,
            "excess": 0,
            "met": True,
            "reviewed": 0,
        }
        assert rows["design-advisory"]["count"] == 1
        assert rows["design-advisory"]["excess"] == 1
        assert rows["design-advisory"]["mode"] == "advise"
        assert rows["layers"]["met"] is True

    def test_enforced_design_exits_1_and_advisory_never_does(
        self, goal: DesignRunner
    ) -> None:
        goal.target('[tool.oo-ratchet.goal.design]\nmode = "enforce"\n' + ADVISORY)
        code, out, _ = goal.show("--json")
        assert code == 1
        assert {t["check"]: t["mode"] for t in json.loads(out)["targets"]} == {
            "design": "enforce",
            "design-advisory": "advise",
        }

    def test_bad_design_config_is_an_error_object_and_exit_2(
        self, goal: DesignRunner
    ) -> None:
        goal.target('[tool.oo-ratchet.goal.design-advisory]\nmode = "enforce"\n')
        code, out, _ = goal.show("--json")
        body = json.loads(out)
        assert code == 2
        assert list(body) == ["error"]
        assert "design-advisory" in body["error"]


def _gap(rule: str, tier: int) -> Gap:
    return Gap("design", rule, f"m_{rule}", "", tier, "")


class TestAllowanceCoversTheLeastImportantGaps:
    """An unmet target's tier counts sum to its excess: the allowance is spent on
    the highest-numbered tier first, so what remains is the most important."""

    def _standings(self) -> Standings:
        gaps = (_gap("a", 0), _gap("b", 0), _gap("c", 0), _gap("d", 1))
        standing = Standing("design", Target(Mode.ADVISE, 2), Distance(gaps))
        return Standings((standing,))

    def test_tier_totals_sum_to_the_excess(self) -> None:
        standings = self._standings()
        assert standings.excess == 2
        assert standings.tier_totals() == {0: 2, 1: 0, 2: 0}

    def test_allowance_is_spent_on_the_highest_tier_first(self) -> None:
        # The most important gap arrives last: only a ranking keeps it.
        gaps = (_gap("e", 1), _gap("d", 1), _gap("a", 0))
        standing = Standing("design", Target(Mode.ADVISE, 2), Distance(gaps))
        assert Standings((standing,)).tier_totals() == {0: 1, 1: 0, 2: 0}

    def test_remaining_gaps_are_the_lowest_tiers_whatever_the_input_order(
        self,
    ) -> None:
        gaps = (_gap("x", 2), _gap("b", 0), _gap("c", 1), _gap("a", 0))
        standing = Standing("design", Target(Mode.ADVISE, 1), Distance(gaps))
        assert Standings((standing,)).tier_totals() == {0: 2, 1: 1, 2: 0}

    def test_text_header_tiers_sum_to_the_gaps_that_remain(self) -> None:
        out = "\n".join(_GoalView(self._standings()).lines())
        assert "2 gaps remain (tier 0: 2, tier 1: 0, tier 2: 0)" in out

    def test_json_tiers_sum_to_the_total(self) -> None:
        body = json.loads(_GoalView(self._standings()).json_text())
        assert body["distance"] == {"total": 2, "tiers": {"0": 2, "1": 0, "2": 0}}


def test_an_allowed_tier_0_gap_of_the_advisory_check_is_to_fix() -> None:
    """``domain-io`` is counted by ``design-advisory`` and is never left."""
    gaps = (_gap("domain-io", 0), _gap("data-clump", 1))
    standing = Standing("design-advisory", Target(Mode.ADVISE, 2), Distance(gaps))
    out = " ".join(_GoalView(Standings((standing,))).lines())
    assert "1 allowed gap remains. Fix it" in out
    assert "1 allowed advisory design finding remains. Review it:" in out


class TestSourceMustBeAPackageDirectory:
    def test_design_only_goal_on_a_file_exits_2(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        goal.target_alone(DESIGN)
        code, out, err = goal.show(src=repo.root / "src" / "app" / "service.py")
        assert (code, out) == (2, "")
        assert "service.py" in err

    def test_layers_goal_on_a_file_exits_2(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        goal.target(LAYERS)
        code, _, err = goal.show(src=repo.root / "src" / "app" / "service.py")
        assert code == 2
        assert "service.py" in err

    def test_json_names_the_file_in_the_error_object(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        goal.target_alone(DESIGN)
        code, out, _ = goal.show("--json", src=repo.root / "src" / "app" / "cli.py")
        assert code == 2
        assert "cli.py" in json.loads(out)["error"]


class TestDesignOnlyScans:
    def test_unparseable_file_exits_2_without_a_layers_target(
        self, goal: DesignRunner, repo: LayersRepo
    ) -> None:
        repo.edit("broken", "def (:\n")
        goal.target_alone(DESIGN)
        code, _, err = goal.show()
        assert code == 2
        assert "broken" in err
