"""Causes, ids, the ranking order, the accept test and the trade-cap key."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import ClassVar

import pytest

from oo_ratchet.core.adapters.goalfixes import FixList
from oo_ratchet.core.application.goalcheck import GoalCheck
from oo_ratchet.core.application.goalplanner import DefaultPlanner
from oo_ratchet.core.application.goalports import Gauge
from oo_ratchet.core.domain.causes import Causes, UnknownCauseError
from oo_ratchet.core.domain.distance import Distance, Standing
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.goalspec import (
    GoalConfigError,
    GoalSpec,
    Target,
)
from oo_ratchet.core.domain.mode import Mode
from oo_ratchet.core.domain.ranking import Ranker
from oo_ratchet.core.domain.standings import Standings

GOLDEN = Path(__file__).with_name("golden_ranking.txt")
RINGS = {
    "a.d1": "domain",
    "a.d2": "domain",
    "a.d3": "domain",
    "a.ad": "adapters",
    "a.app": "application",
}


def gap(
    rule: str,
    module: str,
    symbol: str = "",
    tier: int = 0,
    check: str = "layers",
    detail: str = "",
) -> Gap:
    """Return a gap; the check is layers unless ``check`` says otherwise."""
    return Gap(check, rule, module, symbol, tier, detail)


MIXED = (
    gap("layer-edge", "a.d1", "a.src"),
    gap("layer-edge", "a.d2", "a.src"),
    gap("layer-edge", "a.d3", "a.src"),
    gap("layer-edge", "a.ad", "a.app"),
    gap("layer-edge", "a.app", "a.ad"),
    gap("io-edge", "a.d1", "os"),
    gap("unassigned-module", "a.pkg.x"),
    gap("unassigned-module", "a.pkg.y"),
    gap("unmatched-layer", "ghost"),
    gap("size-cap", "a.big", check="design", tier=0),
    gap("thick-entry", "a.cli", check="design", tier=1),
    gap("primitive-params", "a.p", check="design", tier=1),
    gap("primitive-params", "a.q", check="design", tier=1),
    gap("complexity", "src/a/p.py", check="oo", tier=2),
)
MODES = {
    "layers": Mode.ENFORCE,
    "design": Mode.ENFORCE,
    "oo": Mode.ADVISE,
}


def render(gaps: tuple[Gap, ...], modes: dict[str, Mode]) -> str:
    """Return the ranking as ``id tier clears modules`` lines."""
    ranking = Ranker(modes).rank(Causes(RINGS).group(gaps))
    return "".join(
        f"{c.id} tier={c.tier} clears={c.clears} modules={c.modules}\n"
        for c in ranking.causes
    )


def test_ranking_golden() -> None:
    assert render(MIXED, MODES) == GOLDEN.read_text()


def test_ranking_is_independent_of_the_order_gaps_arrive_in() -> None:
    assert render(tuple(reversed(MIXED)), MODES) == render(MIXED, MODES)


class TestIds:
    def test_edge_cause_groups_by_source_ring_and_target_module(self) -> None:
        causes = Causes(RINGS).group(MIXED[:3])
        assert [c.id for c in causes] == ["layers:edge:domain:a.src"]
        assert causes[0].clears == 3
        assert causes[0].modules == 3

    def test_unmatched_layer_id_names_the_layer(self) -> None:
        cause = Causes(RINGS).group((gap("unmatched-layer", "ghost"),))[0]
        assert cause.id == "layers:layer:ghost"

    def test_io_and_unassigned_ids(self) -> None:
        ids = [c.id for c in Causes(RINGS).group(MIXED[5:8])]
        assert ids == ["layers:io:a.d1", "layers:unassigned:a.pkg"]

    def test_id_ignores_line_detail(self) -> None:
        one = Causes(RINGS).id_of(gap("layer-edge", "a.d1", "a.src", detail="l.3"))
        two = Causes(RINGS).id_of(gap("layer-edge", "a.d1", "a.src", detail="l.99"))
        assert one == two

    def test_data_clump_id_is_the_hash_of_the_shared_names(self) -> None:
        a = gap("data-clump", "a.m", check="design", tier=1, detail="x, y")
        b = gap("data-clump", "a.n", check="design", tier=1, detail="x, y")
        c = gap("data-clump", "a.m", check="design", tier=1, detail="x, z")
        causes = Causes(RINGS).group((a, b, c))
        assert len(causes) == 2
        assert causes[0].id.startswith("design:data-clump:")
        assert len(causes[0].id.rsplit(":", 1)[1]) == 8

    @pytest.mark.parametrize(
        ("cause_id", "check"),
        [
            ("layers:edge:domain:a.src", "layers"),
            ("layers:layer:ghost", "layers"),
            ("design:size-cap:a.big", "design"),
            ("oo:src/a.py", "oo"),
        ],
    )
    def test_well_formed_ids_name_their_check(self, cause_id: str, check: str) -> None:
        assert Causes({}).check_of(cause_id) == check

    @pytest.mark.parametrize(
        "cause_id",
        ["", "x", "layers", "layers:", "layers:edge:domain", "layers:zzz:a", "no:a"],
    )
    def test_malformed_ids_are_unknown(self, cause_id: str) -> None:
        with pytest.raises(UnknownCauseError):
            Causes({}).check_of(cause_id)


class TestRankingKey:
    def _order(self, gaps: tuple[Gap, ...], modes: dict[str, Mode]) -> list[str]:
        return [c.id for c in Ranker(modes).rank(Causes(RINGS).group(gaps)).causes]

    def test_enforced_checks_come_before_advisory_ones_whatever_the_tier(self) -> None:
        gaps = (
            gap("layer-edge", "a.d1", "a.x", tier=2),
            gap("size-cap", "a.big", check="design", tier=0),
        )
        modes = {"layers": Mode.ENFORCE, "design": Mode.ADVISE}
        assert self._order(gaps, modes)[0] == "layers:edge:domain:a.x"

    def test_lower_tier_comes_first(self) -> None:
        gaps = (
            gap("thick-entry", "a.cli", check="design", tier=1),
            gap("size-cap", "a.big", check="design", tier=0),
        )
        assert self._order(gaps, {})[0] == "design:size-cap:a.big"

    def test_more_gaps_cleared_comes_first(self) -> None:
        gaps = (
            gap("layer-edge", "a.ad", "a.app"),
            gap("layer-edge", "a.d1", "a.src"),
            gap("layer-edge", "a.d2", "a.src"),
        )
        assert self._order(gaps, {})[0] == "layers:edge:domain:a.src"

    def test_fewer_modules_comes_first_at_equal_clears(self) -> None:
        one = (gap("io-edge", "a.d1", "os"), gap("io-edge", "a.d1", "sys"))
        two = (gap("layer-edge", "a.d1", "a.s"), gap("layer-edge", "a.d2", "a.s"))
        assert self._order((*two, *one), {})[0] == "layers:io:a.d1"

    def test_id_breaks_the_last_tie(self) -> None:
        gaps = (gap("layer-edge", "a.ad", "a.zed"), gap("layer-edge", "a.ad", "a.app"))
        assert self._order(gaps, {}) == [
            "layers:edge:adapters:a.app",
            "layers:edge:adapters:a.zed",
        ]


def distance(*tiers: int) -> Distance:
    """Return a distance with one distinct gap per entry, at that tier."""
    return Distance(tuple(gap("r", f"m{i}", tier=t) for i, t in enumerate(tiers)))


class TestImproves:
    def test_a_lower_top_tier_total_with_no_new_gaps_improves(self) -> None:
        before = Distance((gap("r", "a", tier=0), gap("r", "b", tier=1)))
        after = Distance((gap("r", "b", tier=1),))
        assert after.improves(before, trade_cap=0)

    def test_no_change_is_not_an_improvement(self) -> None:
        assert not distance(0, 1).improves(distance(0, 1), trade_cap=5)

    def test_a_higher_total_at_the_first_changed_tier_is_a_regression(self) -> None:
        assert not distance(0, 0, 1).improves(distance(0, 1), trade_cap=5)

    def test_trading_a_big_problem_for_small_ones_stops_at_the_cap(self) -> None:
        before = Distance((gap("r", "big", tier=0),))
        after = Distance(tuple(gap("r", f"s{i}", tier=1) for i in range(5)))
        assert after.improves(before, trade_cap=5)
        assert not after.improves(before, trade_cap=4)

    def test_cap_zero_forbids_trades(self) -> None:
        before = Distance((gap("r", "big", tier=0),))
        after = Distance((gap("r", "s", tier=1),))
        assert not after.improves(before, trade_cap=0)

    def test_the_reverse_trade_is_never_an_improvement(self) -> None:
        before = Distance((gap("r", "s", tier=1),))
        after = Distance((gap("r", "big", tier=0),))
        assert not after.improves(before, trade_cap=99)

    def test_a_new_gap_at_a_higher_tier_than_the_change_is_not_a_trade(self) -> None:
        before = Distance((gap("r", "a", tier=1), gap("r", "b", tier=1)))
        after = Distance((gap("r", "a", tier=1), gap("r", "new", tier=0)))
        assert not after.improves(before, trade_cap=9)

    def test_an_unchanged_gap_is_not_an_added_gap(self) -> None:
        before = Distance((gap("r", "big", tier=0), gap("r", "keep", tier=1)))
        after = Distance((gap("r", "keep", tier=1),))
        assert after.improves(before, trade_cap=0)


class TestTradeCapKey:
    LAYERS: ClassVar[dict[str, object]] = {"layers": {"allow": 0}}

    def test_default_is_5(self) -> None:
        assert GoalSpec.from_table(dict(self.LAYERS)).trade_cap == 5

    def test_the_key_sets_it_and_is_not_mistaken_for_a_check(self) -> None:
        spec = GoalSpec.from_table({**self.LAYERS, "trade-cap": 0})
        assert spec.trade_cap == 0

    @pytest.mark.parametrize("bad", [-1, "3", True, 1.5])
    def test_bad_values_are_config_errors(self, bad: object) -> None:
        with pytest.raises(GoalConfigError, match="trade-cap"):
            GoalSpec.from_table({**self.LAYERS, "trade-cap": bad})


def fix_lines(gaps: list[Gap], rings: dict[str, str] | None = None) -> list[str]:
    """Return the full fix list a standing over ``gaps`` prints."""
    standing = Standing(
        "layers", Target(Mode.ENFORCE, 0), Distance(tuple(gaps)), rings or RINGS
    )
    return FixList(DefaultPlanner().steps(Standings((standing,))), None, 5).lines()


class TestAdviceIsStable:
    def test_fix_list_is_the_same_for_every_input_order(self) -> None:
        gaps = [*MIXED, gap("io-edge", "a.d1", "sys"), gap("io-edge", "a.d1", "re")]
        want = fix_lines(gaps)
        for seed in range(50):
            shuffled = sorted(
                gaps, key=lambda g: hashlib.sha256(f"{seed}{g}".encode()).digest()
            )
            assert fix_lines(shuffled) == want

    def test_io_cause_names_every_imported_module(self) -> None:
        gaps = [gap("io-edge", "a.d1", "sys"), gap("io-edge", "a.d1", "os")]
        assert "imports os, sys," in " ".join(" ".join(fix_lines(gaps)).split())

    def test_mixed_rule_cause_counts_and_advises_each_rule(self) -> None:
        gaps = [
            gap("unresolvable-import", "a.pkg.y", "x"),
            gap("unassigned-module", "a.pkg.x"),
        ]
        for order in (gaps, gaps[::-1]):
            text = " ".join(" ".join(fix_lines(order)).split())
            assert "1 module belongs to no layer" in text
            assert "1 module imports past the package root" in text
            assert "Add the module to a layer" in text
            assert "relative import stay inside" in text


class TestFailClosed:
    def test_a_missing_ring_is_an_error(self) -> None:
        with pytest.raises(GoalConfigError, match=r"a\.nowhere"):
            Causes(RINGS).id_of(gap("layer-edge", "a.nowhere", "a.src"))

    def test_an_unknown_layers_rule_is_an_error(self) -> None:
        with pytest.raises(GoalConfigError, match="mystery"):
            Causes(RINGS).id_of(gap("mystery", "a.d1"))


def test_default_trade_cap_is_the_one_constant() -> None:
    assert GoalSpec.DEFAULT_TRADE_CAP == 5
    assert GoalSpec.from_table({"layers": {}}).trade_cap == GoalSpec.DEFAULT_TRADE_CAP


class _BareGauge(Gauge):
    """A gauge that does not know rings: Units 2 to 4 gauges need not."""

    @property
    def check(self) -> str:
        return "layers"

    def gaps(self) -> tuple[Gap, ...]:
        return ()


def test_a_gauge_without_rings_still_measures() -> None:
    standing = GoalCheck(Target(Mode.ADVISE, 0), _BareGauge()).standing()
    assert standing.rings == {}


class _StructuralGauge:
    """A gauge that satisfies Gauge structurally, without inheriting it."""

    @property
    def check(self) -> str:
        return "layers"

    def gaps(self) -> tuple[Gap, ...]:
        return ()


def test_a_structural_gauge_still_measures() -> None:
    standing = GoalCheck(Target(Mode.ADVISE, 0), _StructuralGauge()).standing()
    assert standing.rings == {}


COLON_RINGS = {"a.x": "core:api", "a.y": "core:api", "a.z": "domain"}


def every_kind() -> list[Gap]:
    """Return one gap of each kind, with colons in a layer name and a path."""
    return [
        gap("layer-edge", "a.x", "a.t"),
        gap("io-edge", "a.z", "builtins.open"),
        gap("unassigned-module", "a.pkg.m"),
        gap("unresolvable-import", "a.pkg.n", "x"),
        gap("unmatched-layer", "core:ghost"),
        gap("size-cap", "svc", check="design"),
        gap("data-clump", "svc", check="design", tier=1, detail="x, y"),
        gap("primitive-params", "svc", check="design-advisory", tier=1),
        gap("complexity", "src/a:b.py", check="oo", tier=2),
        gap("lcom", "src/a:b.py", check="coupling", tier=2),
        gap("noqa", "src/a:b.py", check="suppressions", tier=2),
    ]


class TestEveryPrintedIdIsAccepted:
    def test_round_trip_over_every_cause_kind_with_colon_names(self) -> None:
        causes = Causes(COLON_RINGS)
        for cause in causes.group(tuple(every_kind())):
            assert causes.check_of(cause.id) == cause.check, cause.id

    def test_colon_named_layer_reads_back_in_the_reason(self) -> None:
        text = " ".join(fix_lines([gap("layer-edge", "a.x", "a.t")], COLON_RINGS))
        assert "core:api" in text

    def test_ids_with_different_colons_stay_distinct(self) -> None:
        one = Causes({"a.x": "core:api"}).id_of(gap("layer-edge", "a.x", "a.t"))
        two = Causes({"a.x": "core"}).id_of(gap("layer-edge", "a.x", "api:a.t"))
        assert one != two

    def test_module_of_decodes_the_module(self) -> None:
        causes = Causes(COLON_RINGS)
        cause_id = causes.id_of(gap("layer-edge", "a.x", "a:t"))
        assert causes.module_of(cause_id) == "a:t"


class TestMalformedDesignIds:
    @pytest.mark.parametrize(
        "cause_id",
        [
            "design:no-such-rule:svc",
            "design:size-cap",
            "design:size-cap:",
            "design-advisory:primitive-parms:svc",
            "design:data-clump:nothex",
            "design:data-clump:abcdef0",
        ],
    )
    def test_are_unknown(self, cause_id: str) -> None:
        with pytest.raises(UnknownCauseError):
            Causes({}).check_of(cause_id)

    def test_known_rule_and_clump_hash_are_accepted(self) -> None:
        assert Causes({}).check_of("design:size-cap:svc") == "design"
        assert Causes({}).check_of("design:data-clump:0123abcd") == "design"


class TestDesignCauseIds:
    """Design cause ids are a contract: a printed id must name the same cause later."""

    def test_non_ascii_clump_id_is_pinned(self) -> None:
        clump = gap("data-clump", "a.m", check="design", tier=1, detail="größe, ñame")
        assert Causes({}).id_of(clump) == "design:data-clump:d5518117"

    def test_module_with_percent_and_colon_id_is_pinned(self) -> None:
        cap = gap("size-cap", "a%b:c", check="design-advisory", tier=1)
        assert Causes({}).id_of(cap) == "design-advisory:size-cap:a%25b%3Ac"

    def test_gap_names_the_clump_by_the_digest_of_its_shared_names(self) -> None:
        clump = gap("data-clump", "a.m", check="design", tier=1, detail="größe, ñame")
        assert clump.design_key() == ("data-clump", "d5518117")

    def test_gap_names_other_rules_by_the_raw_module(self) -> None:
        cap = gap("size-cap", "a%b:c", check="design-advisory", tier=1)
        assert cap.design_key() == ("size-cap", "a%b:c")


class TestReasonWording:
    @staticmethod
    def _text(gaps: list[Gap]) -> str:
        return " ".join(" ".join(fix_lines(gaps)).split())

    def test_advice_for_other_rules_names_the_design_command(self) -> None:
        text = self._text([gap("mystery-rule", "m", check="design-advisory", tier=1)])
        assert "oo-ratchet design" in text
        assert "oo-ratchet design-advisory" not in text

    def test_shared_clump_names_every_module(self) -> None:
        a = gap("data-clump", "a.m", check="design", tier=1, detail="x, y")
        b = gap("data-clump", "a.n", check="design", tier=1, detail="x, y")
        text = self._text([a, b])
        assert "2 modules" in text
        assert "a.m" in text
        assert "a.n" in text

    def test_open_call_is_named_as_a_call(self) -> None:
        text = self._text([gap("io-edge", "a.d1", "builtins.open")])
        assert "imports or calls open (builtins.open)" in text
        assert "calls open()" not in text

    def test_imports_and_calls_are_both_named(self) -> None:
        gaps = [gap("io-edge", "a.d1", "builtins.open"), gap("io-edge", "a.d1", "os")]
        assert (
            "imports os and imports or calls open (builtins.open), which do IO"
            in self._text(gaps)
        )


class TestCanonicalIds:
    @pytest.mark.parametrize(
        "cause_id", ["oo:src/a%b.py", "oo:src/a%.py", "oo:a%2Fb", "layers:io:a%3a"]
    )
    def test_unescaped_percent_is_malformed(self, cause_id: str) -> None:
        with pytest.raises(UnknownCauseError):
            Causes({}).check_of(cause_id)

    def test_escaped_percent_and_colon_are_accepted(self) -> None:
        assert Causes({}).check_of("oo:src/a%25b%3Ac.py") == "oo"

    def test_printed_id_of_a_percent_path_round_trips(self) -> None:
        causes = Causes({})
        cause_id = causes.id_of(gap("complexity", "src/a%b.py", check="oo", tier=2))
        assert cause_id == "oo:src/a%25b.py"
        assert causes.check_of(cause_id) == "oo"


def test_generic_advice_has_a_placeholder_source_when_none_is_known() -> None:
    text = " ".join(fix_lines([gap("mystery-rule", "m", check="oo", tier=2)]))
    assert "oo-ratchet oo <src>" in text
