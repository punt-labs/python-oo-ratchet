"""The layers operations over in-memory ports: no git, no filesystem."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from oo_ratchet.core.adapters.edgebasescan import NO_ROWS
from oo_ratchet.core.application.edgeops import EdgeCheck, EdgeUpdate
from oo_ratchet.core.application.edgeports import (
    BaseCodeScan,
    EdgePorts,
    Survey,
    Tighten,
    Tightened,
)
from oo_ratchet.core.domain.edges import EdgeBook, EdgeRecord, EdgeVerdict
from oo_ratchet.core.domain.layer_config import LayerConfig, LayerConfigError
from oo_ratchet.core.domain.layer_edges import Edge, Violation
from oo_ratchet.core.domain.verdicts import Failure

BASE = "base0"
CURRENT = LayerConfig({})
BEFORE = LayerConfig({"domain": ["app.kernel"]})
KERNEL = Edge("app.kernel", "app.service")
SERVICE = Edge("app.service", "app.cli")
OTHER = Edge("other.a", "other.b")


@dataclass
class Scan:
    """A scan of package ``app`` with the given violating edges."""

    found: tuple[Edge, ...] = ()
    package: str = "app"
    modules: tuple[str, ...] = ("app", "app.kernel")
    io_edges: frozenset[Edge] = frozenset()
    unassigned: tuple[str, ...] = ()
    problems: tuple[str, ...] = ()
    config_path: Path | None = None
    asked: list[tuple[object, ...]] = field(default_factory=list)

    @property
    def violations(self) -> tuple[Violation, ...]:
        return tuple(Violation(e, "kernel", "service") for e in self.found)

    @property
    def edges(self) -> frozenset[Edge]:
        return frozenset(self.found)

    def held_edges(
        self, config: LayerConfig, shared: Iterable[str], exclude: Iterable[Edge]
    ) -> list[Edge]:
        self.asked.append((config, shared, exclude))
        return []

    def tightened_over(
        self, base: LayerConfig, scan_base: BaseCodeScan
    ) -> frozenset[Edge]:
        found = scan_base((CURRENT, base))
        return self.edges & (found[0] - found[1]) if found else frozenset()

    def widened_over(self, base: LayerConfig) -> list[str]:
        self.asked.append((base,))
        return []

    def relabelled_over(self, base: LayerConfig, shared: Iterable[str]) -> list[str]:
        self.asked.append((base, shared))
        return []

    def moved_over(
        self, base: LayerConfig, shared: Iterable[str]
    ) -> dict[str, tuple[str | None, str | None]]:
        self.asked.append((base, shared))
        return {}


@dataclass
class History:
    refs: dict[str | None, str] = field(default_factory=lambda: {None: BASE})
    books: dict[str, EdgeBook] = field(default_factory=dict)
    exists: bool = False
    broken_policy: bool = False
    policy: LayerConfig | None = None
    asked: list[tuple[object, ...]] = field(default_factory=list)

    def resolve(self, ref: str | None) -> str | None:
        return self.refs.get(ref)

    def adopted_at(self, ref: str) -> bool:
        return ref in self.books

    def edges_at(self, ref: str) -> EdgeBook | None:
        return self.books.get(ref)

    def has_package(self, ref: str, package: str) -> bool:
        self.asked.append((ref, package))
        return self.exists

    def policy_at(
        self, ref: str, config_path: Path | None, *, strict: bool
    ) -> LayerConfig | None:
        self.asked.append((ref, config_path, strict))
        if self.broken_policy:
            raise LayerConfigError("layer config is outside the repository")
        return self.policy

    def shared_at(self, ref: str, modules: Iterable[str], package: str) -> list[str]:
        self.asked.append((ref, package))
        return list(modules)

    def head(self) -> str | None:
        return "abc1234"


@dataclass
class Store:
    held: EdgeBook | None = None
    saves: list[EdgeBook] = field(default_factory=list)
    restored: list[str | None] = field(default_factory=list)
    stuck: bool = False

    @property
    def path(self) -> str:
        return "layers.json"

    def exists(self) -> bool:
        return self.held is not None

    def book(self) -> EdgeBook:
        return self.held or EdgeBook()

    def scoped(self, package: str) -> frozenset[Edge]:
        return self.book().scoped(package)

    def save(self, book: EdgeBook) -> None:
        self.saves.append(book)
        self.held = book

    def snapshot(self) -> str | None:
        return "before"

    def restore(self, text: str | None) -> None:
        if self.stuck:
            raise PermissionError("read-only")
        self.restored.append(text)


@dataclass
class Audit:
    records: list[EdgeRecord] = field(default_factory=list)
    broken: bool = False
    failure: Exception | None = None

    def append(self, record: EdgeRecord) -> None:
        if self.broken:
            raise OSError("disk full")
        if self.failure is not None:
            raise self.failure
        self.records.append(record)


@dataclass
class Tree:
    present: set[str] = field(default_factory=set)

    def has_package(self, name: str) -> bool:
        return name in self.present


def no_code(_scan: Survey, _base: str | None, wanted: frozenset[Edge]) -> Tightened:
    note = f"base code at base0 could not be scanned: absent; {NO_ROWS}"
    return frozenset(), (note,) if wanted else ()


def code_holding(now: set[Edge], then: set[Edge]) -> Tighten:
    """Return a tightening port whose base code violates ``now`` and ``then``."""

    def tighten(scan: Survey, _base: str | None, _wanted: frozenset[Edge]) -> Tightened:
        return scan.tightened_over(
            BEFORE, lambda _: (frozenset(now), frozenset(then))
        ), ()

    return tighten


def ports(
    history: History,
    store: Store,
    audit: Audit | None = None,
    tree: Tree | None = None,
    tighten: Tighten = no_code,
) -> EdgePorts:
    return EdgePorts(history, store, audit or Audit(), tree or Tree(), tighten)


def check(history: History, store: Store, scan: Scan, **flags: bool) -> list[str]:
    run = EdgeCheck(ports(history, store)).run
    args = {"require_base": False, "tripwire": False, "allow_config_change": False}
    verdict = run(scan, base_ref=None, **{**args, **flags})
    return [f.kind for f in verdict.failures]


def tightened_check(now: set[Edge], then: set[Edge]) -> list[str]:
    """Check a tree whose baseline grew by SERVICE, under a changed policy."""
    history = History(books={BASE: EdgeBook()}, exists=True, policy=BEFORE)
    store = Store(EdgeBook(frozenset({SERVICE})))
    run = EdgeCheck(ports(history, store, tighten=code_holding(now, then))).run
    verdict = run(
        Scan((SERVICE,)),
        base_ref=None,
        require_base=False,
        tripwire=False,
        allow_config_change=True,
    )
    return [f.kind for f in verdict.failures]


def tightened_update(now: set[Edge], then: set[Edge]) -> tuple[bool, list[Edge]]:
    """Update a tree whose scan gained SERVICE, under a changed policy."""
    history = History(books={BASE: EdgeBook()}, exists=True, policy=BEFORE)
    store = Store(EdgeBook(frozenset({KERNEL})))
    code = code_holding(now, then)
    verdict = EdgeUpdate(ports(history, store, tighten=code)).run(
        Scan((KERNEL, SERVICE)), source=None, config_change=True
    )
    return verdict.passed, sorted(store.book().edges)


class TestTightening:
    def test_an_edge_only_the_current_policy_condemns_is_accepted(self) -> None:
        assert tightened_check({SERVICE}, set()) == []

    def test_an_edge_the_base_policy_condemned_too_is_refused(self) -> None:
        assert tightened_check({SERVICE}, {SERVICE}) == ["baseline-grown"]

    def test_an_edge_absent_from_the_base_code_is_refused(self) -> None:
        assert tightened_check(set(), set()) == ["baseline-grown"]

    def test_update_writes_an_edge_only_the_current_policy_condemns(self) -> None:
        assert tightened_update({SERVICE}, set()) == (True, [KERNEL, SERVICE])

    def test_update_refuses_an_edge_the_base_policy_condemned_too(self) -> None:
        assert tightened_update({SERVICE}, {SERVICE}) == (False, [KERNEL])

    def test_update_refuses_an_edge_absent_from_the_base_code(self) -> None:
        assert tightened_update(set(), set()) == (False, [KERNEL])

    def test_a_base_that_cannot_answer_says_so_beside_the_refusal(self) -> None:
        history = History(books={BASE: EdgeBook()}, exists=True, policy=BEFORE)
        store = Store(EdgeBook(frozenset({SERVICE})))
        verdict = EdgeCheck(ports(history, store)).run(
            Scan((SERVICE,)),
            base_ref=None,
            require_base=False,
            tripwire=False,
            allow_config_change=True,
        )
        assert "no rows were accepted as policy tightening" in verdict.notes[0]


class TestBook:
    def test_scoped_keeps_the_packages_rows(self) -> None:
        book = EdgeBook(frozenset({KERNEL, OTHER}))
        assert book.scoped("app") == {KERNEL}
        assert book.foreign_roots("app") == {"other"}
        assert book.rooted_in({"other"}) == {OTHER}

    def test_replaced_drops_then_adds(self) -> None:
        book = EdgeBook(frozenset({KERNEL, OTHER}))
        assert book.replaced(frozenset({KERNEL}), frozenset({SERVICE})).edges == {
            OTHER,
            SERVICE,
        }


class TestCheck:
    def test_new_violation_fails(self) -> None:
        history, store = History(books={BASE: EdgeBook()}), Store(EdgeBook())
        assert check(history, store, Scan((KERNEL,))) == ["new-violations"]

    def test_stale_entry_fails(self) -> None:
        book = EdgeBook(frozenset({KERNEL}))
        history, store = History(books={BASE: book}), Store(book)
        assert check(history, store, Scan()) == ["stale-entries"]

    def test_baseline_grown_past_the_base_fails(self) -> None:
        history = History(books={BASE: EdgeBook()}, exists=True)
        store = Store(EdgeBook(frozenset({KERNEL})))
        assert check(history, store, Scan((KERNEL,))) == ["baseline-grown"]

    def test_unchanged_passes(self) -> None:
        book = EdgeBook(frozenset({KERNEL}))
        history, store = History(books={BASE: book}), Store(book)
        assert check(history, store, Scan((KERNEL,))) == []

    def test_unassigned_module_fails(self) -> None:
        history, store = History(books={BASE: EdgeBook()}), Store(EdgeBook())
        scan = Scan(problems=("unassigned module: app.stray",))
        assert check(history, store, scan) == ["not-covered"]

    def test_tree_without_a_baseline_fails_when_the_base_has_one(self) -> None:
        history = History(books={BASE: EdgeBook()})
        assert check(history, Store(None), Scan()) == ["tree-no-baseline"]

    def test_no_base_bootstraps_without_a_baseline(self) -> None:
        assert check(History(refs={}), Store(None), Scan()) == []

    def test_no_base_fails_with_a_baseline(self) -> None:
        assert check(History(refs={}), Store(EdgeBook()), Scan()) == ["base-stale"]

    def test_no_base_fails_when_required(self) -> None:
        kinds = check(History(refs={}), Store(None), Scan(), require_base=True)
        assert kinds == ["base-unresolvable"]

    def test_base_without_a_baseline_bootstraps_before_main_adopts(self) -> None:
        store = Store(EdgeBook(frozenset({KERNEL})))
        assert check(History(), store, Scan((KERNEL,))) == ["tip-unresolvable"]
        history = History(refs={None: BASE, "origin/main": "tip"})
        assert check(history, store, Scan((KERNEL,))) == []
        assert check(history, store, Scan((SERVICE,))) == [
            "new-violations",
            "stale-entries",
        ]

    def test_base_without_a_baseline_fails_the_tripwire(self) -> None:
        kinds = check(History(), Store(None), Scan(), tripwire=True)
        assert kinds == ["tripwire-no-baseline"]

    def test_the_verdict_names_the_base_it_compared_with(self) -> None:
        book = EdgeBook(frozenset({KERNEL}))
        tip = {None: BASE, "origin/main": "tip"}
        for history, base in (
            (History(refs={}), ""),
            (History(refs=tip), BASE),
            (History(books={BASE: book}), BASE),
        ):
            store = Store(book) if base else Store(None)
            verdict = EdgeCheck(ports(history, store)).run(
                Scan((KERNEL,)),
                base_ref=None,
                require_base=False,
                tripwire=False,
                allow_config_change=False,
            )
            assert verdict.base == base

    def test_a_package_new_to_the_base_adopts_its_own_rows(self) -> None:
        """The base holds rows, but none for this package and no trace of it."""
        history = History(books={BASE: EdgeBook(frozenset({OTHER}))}, exists=False)
        store = Store(EdgeBook(frozenset({KERNEL, OTHER})))
        assert check(history, store, Scan((KERNEL,))) == []


class TestUpdate:
    def _run(
        self, store: Store, scan: Scan, audit: Audit, tree: Tree | None = None
    ) -> EdgeVerdict:
        update = EdgeUpdate(ports(History(), store, audit, tree))
        return update.run(scan, source="PR-1", config_change=False)

    def test_first_update_adopts_every_violation(self) -> None:
        store, audit = Store(), Audit()
        result = self._run(store, Scan((KERNEL,)), audit)
        assert result.passed
        assert store.saves == [EdgeBook(frozenset({KERNEL}))]
        (record,) = audit.records
        assert (record.verdict, record.added, record.source) == (
            "adopt",
            frozenset({KERNEL}),
            "PR-1",
        )

    def test_a_new_violation_is_refused_and_nothing_is_written(self) -> None:
        store, audit = Store(EdgeBook(frozenset({KERNEL}))), Audit()
        result = self._run(store, Scan((KERNEL, SERVICE)), audit)
        assert result.failures == (Failure("refuse-new", (str(SERVICE),)),)
        assert (store.saves, audit.records) == ([], [])

    def test_a_fix_shrinks_the_baseline(self) -> None:
        store, audit = Store(EdgeBook(frozenset({KERNEL}))), Audit()
        assert self._run(store, Scan(), audit).passed
        assert store.saves == [EdgeBook()]
        assert audit.records[0].removed == {KERNEL}

    def test_rows_of_a_deleted_package_are_retired(self) -> None:
        store = Store(EdgeBook(frozenset({KERNEL, OTHER})))
        audit = Audit()
        self._run(store, Scan((KERNEL,)), audit, Tree({"app"}))
        assert store.saves == [EdgeBook(frozenset({KERNEL}))]
        assert audit.records[0].retired == {OTHER}

    def test_rows_of_a_live_package_stay(self) -> None:
        store = Store(EdgeBook(frozenset({KERNEL, OTHER})))
        self._run(store, Scan((KERNEL,)), Audit(), Tree({"app", "other"}))
        assert store.saves == [EdgeBook(frozenset({KERNEL, OTHER}))]

    def test_a_failed_audit_puts_the_baseline_back(self) -> None:
        store, audit = Store(), Audit(broken=True)
        with pytest.raises(OSError, match="disk full"):
            self._run(store, Scan((KERNEL,)), audit)
        assert store.restored == ["before"]

    def test_any_audit_failure_puts_the_baseline_back(self) -> None:
        store, audit = Store(), Audit(failure=RuntimeError("encoder broke"))
        with pytest.raises(RuntimeError, match="encoder broke"):
            self._run(store, Scan((KERNEL,)), audit)
        assert store.restored == ["before"]
        assert audit.records == []

    def test_a_failed_restore_is_logged_and_the_audit_failure_raised(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        store = Store(stuck=True)
        audit = Audit(failure=RuntimeError("encoder broke"))
        with pytest.raises(RuntimeError, match="encoder broke") as raised:
            self._run(store, Scan((KERNEL,)), audit)
        assert isinstance(raised.value.__cause__, PermissionError)
        errors = [r for r in caplog.records if r.levelname == "ERROR"]
        assert len(errors) == 1
        assert "layers.json" in errors[0].getMessage()
        assert "without its audit entry" in errors[0].getMessage()


class TestUpdateWithConfigChange:
    """Moves are measured before anything is written, against a resolvable base."""

    def test_a_failed_base_policy_read_writes_nothing(self) -> None:
        store, audit = Store(), Audit()
        update = EdgeUpdate(ports(History(broken_policy=True), store, audit))
        with pytest.raises(LayerConfigError):
            update.run(Scan((KERNEL,)), source=None, config_change=True)
        assert (store.saves, store.restored, audit.records) == ([], [], [])

    def test_an_unresolvable_merge_base_is_refused(self) -> None:
        store, audit = Store(), Audit()
        update = EdgeUpdate(ports(History(refs={}), store, audit))
        result = update.run(Scan((KERNEL,)), source=None, config_change=True)
        assert [f.kind for f in result.failures] == ["update-base-unresolvable"]
        assert (store.saves, audit.records) == ([], [])

    def test_without_the_flag_no_base_is_needed(self) -> None:
        store, audit = Store(), Audit()
        update = EdgeUpdate(ports(History(refs={}), store, audit))
        assert update.run(Scan((KERNEL,)), source=None, config_change=False).passed
        assert audit.records[0].moved == {}

    def test_without_the_flag_the_base_policy_is_still_read(self) -> None:
        store, audit = Store(), Audit()
        update = EdgeUpdate(ports(History(broken_policy=True), store, audit))
        with pytest.raises(LayerConfigError):
            update.run(Scan((KERNEL,)), source=None, config_change=False)
        assert (store.saves, audit.records) == ([], [])
