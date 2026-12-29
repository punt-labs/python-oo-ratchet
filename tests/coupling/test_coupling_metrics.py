"""Unit tests for the per-module LCOM computation in the coupling scorer."""

from __future__ import annotations

import ast
import textwrap

import pytest

from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.coupling.metrics import module_coupling_metrics
from oo_ratchet.coupling.packagemodules import PackageModules


def _score(source: str) -> dict[str, float | int]:
    tree = ast.parse(textwrap.dedent(source))
    resolver = ImportResolver(
        "mod", PackageModules(frozenset({"mod"}), "pkg", flat=False)
    )
    return module_coupling_metrics(tree, resolver)


def test_frozen_dataclass_public_fields_score_cohesive() -> None:
    """A frozen dataclass value object whose methods share public fields is cohesive.

    Regression for vox-yzme: LCOM previously counted only ``_``-prefixed
    ``self`` references, so a ``SelectionRequest``-shaped value object read
    as if every method touched disjoint state and scored the maximal 1.0.
    """
    metrics = _score(
        """
        from dataclasses import dataclass
        from typing import final

        @final
        @dataclass(frozen=True, slots=True)
        class Selection:
            style: str | None = None
            vibe: str | None = None
            name: str | None = None

            def is_empty(self) -> bool:
                return self.style is None and self.vibe is None and self.name is None

            def matches(self, other: "Selection") -> bool:
                return (
                    self.style == other.style
                    and self.vibe == other.vibe
                    and self.name == other.name
                )

            def with_style(self, style: str) -> "Selection":
                return Selection(style, self.vibe, self.name)
        """
    )
    assert metrics["max_lcom"] == 0.0


def test_private_field_cohesion_still_counted() -> None:
    """Underscore-prefixed fields keep counting as shared state."""
    metrics = _score(
        """
        class Box:
            def __new__(cls, value: int) -> "Box":
                self = super().__new__(cls)
                self._value = value
                return self

            def get(self) -> int:
                return self._value

            def doubled(self) -> int:
                return self._value * 2
        """
    )
    assert metrics["max_lcom"] == 0.0


def test_shared_helper_calls_do_not_fake_cohesion() -> None:
    """A shared ``self.helper()`` call is method dispatch, not shared state.

    LCOM measures data cohesion; the call target ``helper`` is not a field.
    Two methods that both call ``self.helper()`` but touch no common
    ``self.<field>`` are data-disjoint and must score LCOM 1.0.
    """
    metrics = _score(
        """
        class Split:
            a: int = 1
            b: int = 2

            def helper(self) -> None:
                pass

            def reads_a(self) -> int:
                self.helper()
                return self.a

            def reads_b(self) -> int:
                self.helper()
                return self.b
        """
    )
    assert metrics["max_lcom"] == 1.0


def test_calls_through_stored_callable_fields_count_as_shared_state() -> None:
    """A call through a field holding an injected callable is a use of that field.

    Regression for PL-1951: ``__new__`` stores ``self._run`` and
    ``self._persist``, and ``run`` calls both. The call target is a field,
    not a method of the class, so both methods share it and LCOM is 0, not 1.0.
    """
    metrics = _score(
        """
        from collections.abc import Callable

        class Command:
            _run: Callable[[str], int]
            _persist: Callable[[int], None]

            def __new__(
                cls, run: Callable[[str], int], persist: Callable[[int], None]
            ) -> "Command":
                self = super().__new__(cls)
                self._run = run
                self._persist = persist
                return self

            def run(self, arg: str) -> None:
                self._persist(self._run(arg))
        """
    )
    assert metrics["max_lcom"] == 0.0


def test_calls_to_static_class_and_property_methods_are_dispatch() -> None:
    """A call to any method defined on the class, decorated or not, is dispatch."""
    metrics = _score(
        """
        class Split:
            a: int = 1
            b: int = 2

            @staticmethod
            def tool() -> None:
                pass

            @classmethod
            def make(cls) -> None:
                pass

            @property
            def getter(self) -> object:
                return print

            def reads_a(self) -> int:
                self.tool()
                self.make()
                self.getter()
                return self.a

            def reads_b(self) -> int:
                self.tool()
                self.make()
                self.getter()
                return self.b
        """
    )
    assert metrics["max_lcom"] == 1.0


def test_mixed_method_calls_and_stored_callable_calls() -> None:
    """Method calls stay dispatch while a shared stored callable joins the pair.

    ``reads_a`` and ``reads_b`` share only the ``helper`` method (dispatch) and
    the ``_hook`` field called through; ``other`` and ``helper`` touch neither.
    Of the six pairs of the four instance methods, only (reads_a, reads_b) is
    joined, by ``_hook``: LCOM 5/6.
    """
    metrics = _score(
        """
        from collections.abc import Callable

        class Mixed:
            a: int = 1
            b: int = 2
            c: int = 3
            _hook: Callable[[], None] = print

            def helper(self) -> None:
                pass

            def reads_a(self) -> int:
                self.helper()
                self._hook()
                return self.a

            def reads_b(self) -> int:
                self.helper()
                self._hook()
                return self.b

            def other(self) -> int:
                return self.c
        """
    )
    assert metrics["max_lcom"] == 0.833


def test_calls_to_an_inherited_method_are_dispatch_not_shared_state() -> None:
    """A method the class does not store is dispatch, defined here or inherited.

    Two methods that both call ``self.helper()`` from a base class share no
    field; only an attribute the class stores (assigned on ``self``, annotated
    in the body, or in ``__slots__``) is data when called through.
    """
    metrics = _score(
        """
        class Base:
            def helper(self) -> None:
                pass

        class Child(Base):
            a: int = 1
            b: int = 2

            def reads_a(self) -> int:
                self.helper()
                return self.a

            def reads_b(self) -> int:
                self.helper()
                return self.b
        """
    )
    assert metrics["max_lcom"] == 1.0


def test_a_slot_field_called_through_is_shared_state() -> None:
    metrics = _score(
        """
        class Slotted:
            __slots__ = ("_run",)

            def first(self) -> None:
                self._run()

            def second(self) -> None:
                self._run()
        """
    )
    assert metrics["max_lcom"] == 0.0


def test_a_class_body_alias_of_a_method_is_dispatch_not_data() -> None:
    """``execute = run``, a partialmethod or a staticmethod wrapper is a method.

    Calling one is dispatch; it must not join two methods that share no field.
    Each class scores as main scores it: the alias adds nothing.
    """
    cases = {
        """
        class Alias:
            def __init__(self) -> None:
                self.a = 1
                self.b = 2

            def run(self) -> int:
                return 0

            execute = run

            def f(self) -> int:
                return self.a + self.execute()

            def g(self) -> int:
                return self.b + self.execute()
        """: 0.667,
        """
        from functools import partialmethod

        class Partial:
            def __init__(self) -> None:
                self.a = 1
                self.b = 2

            def _move(self, n: int) -> int:
                return n

            _go = partialmethod(_move, 1)

            def f(self) -> int:
                return self.a + self._go()

            def g(self) -> int:
                return self.b + self._go()
        """: 0.667,
        """
        import json

        class Static:
            _parse = staticmethod(json.loads)

            def __init__(self) -> None:
                self.a = 1

            def f(self) -> object:
                return self._parse(self.a)

            def g(self) -> object:
                return self._parse("{}")
        """: 0.667,
    }
    for source, expected in cases.items():
        assert _score(source)["max_lcom"] == expected, source.split("class ")[1][:8]


def test_a_callable_stored_only_in_the_constructor_is_shared_state() -> None:
    """No class-body annotation: the store in ``__new__`` alone makes it a field."""
    metrics = _score(
        """
        class Command:
            def __new__(cls, run, persist):
                self = super().__new__(cls)
                self._run = run
                self._persist = persist
                return self

            def run(self, arg):
                self._persist(self._run(arg))
        """
    )
    assert metrics["max_lcom"] == 0.0


def test_stores_and_annotations_that_are_not_this_instance_add_no_field() -> None:
    """A nested class's own ``self.helper``, or a bare annotation of an inherited
    method, does not make ``self.helper()`` a field of the outer class."""
    cases = (
        """
        class Base:
            def helper(self) -> None:
                pass

        class Outer(Base):
            a: int = 1
            b: int = 2

            def reads_a(self) -> int:
                class Inner:
                    def __init__(self) -> None:
                        self.helper = print
                self.helper()
                return self.a

            def reads_b(self) -> int:
                self.helper()
                return self.b
        """,
        """
        from collections.abc import Callable

        class Base:
            def helper(self) -> None:
                pass

        class Child(Base):
            a: int = 1
            b: int = 2
            helper: Callable[[], None]

            def reads_a(self) -> int:
                self.helper()
                return self.a

            def reads_b(self) -> int:
                self.helper()
                return self.b
        """,
    )
    for source in cases:
        assert _score(source)["max_lcom"] == 1.0


def test_every_slots_spelling_declares_its_fields() -> None:
    template = """
        class Slotted:
            {slots}

            def first(self) -> None:
                self._run()

            def second(self) -> None:
                self._run()
        """
    for slots in (
        '__slots__: tuple[str, ...] = ("_run",)',
        '__slots__ = {"_run": "the injected runner"}',
        '__slots__ = ["_run"]',
        '__slots__ = "_run"',
    ):
        assert _score(template.format(slots=slots))["max_lcom"] == 0.0, slots


def test_any_wrapper_of_a_method_in_the_class_body_is_a_method() -> None:
    """A call wrapping a ``def`` of the class binds a method, whatever the wrapper.

    ``singledispatchmethod(_render)``, ``abstractmethod(_hook)`` and a decorator
    factory ``lru_cache(maxsize=None)(_load)`` all bind methods; two methods
    calling the binding share no data. Each scores 0.667, as main scores it.
    """
    template = """
        import abc
        import functools

        class Repo:
            def __init__(self) -> None:
                self.a = 1
                self.b = 2

            def _target(self, key: int) -> int:
                return key

            bound = {wrapper}

            def reads_a(self) -> int:
                return self.a + self.bound(1)

            def reads_b(self) -> int:
                return self.b + self.bound(2)
        """
    for wrapper in (
        "functools.singledispatchmethod(_target)",
        "abc.abstractmethod(_target)",
        "functools.lru_cache(maxsize=None)(_target)",
    ):
        source = template.format(wrapper=wrapper)
        assert _score(source)["max_lcom"] == 0.667, wrapper


def test_a_class_body_name_deleted_again_is_not_stored() -> None:
    """``hook = print`` then ``del hook`` leaves ``self.hook()`` to the base."""
    metrics = _score(
        """
        class Base:
            def hook(self) -> None:
                pass

        class Child(Base):
            a: int = 1
            b: int = 2
            hook = print
            del hook

            def reads_a(self) -> int:
                self.hook()
                return self.a

            def reads_b(self) -> int:
                self.hook()
                return self.b
        """
    )
    assert metrics["max_lcom"] == 1.0


INHERITED = """
        import functools
        from collections.abc import Callable

        class Base:
            def hook(self) -> None:
                pass

        class Other:
            def run(self) -> None:
                pass

        class Child(Base, Other):
            {body}

            def __init__(self) -> None:
                self.a = 1
                self.b = 2

            def reads_a(self) -> int:
                {extra}
                {call}
                return self.a

            def reads_b(self) -> int:
                {call}
                return self.b
        """


def _inherited(body: str, extra: str = "pass") -> tuple[float, float]:
    """Return Child's LCOM with and without its two ``self.hook()`` calls.

    Base and Other have one method each, so only Child is scored. Equal values
    mean ``self.hook()`` is dispatch; a lower first value means it is data.
    """
    scores = []
    for call in ("self.hook()", "pass"):
        source = INHERITED.format(
            body=body.replace("\n", "\n            "), extra=extra, call=call
        )
        scores.append(float(_score(source)["max_lcom"]))
    return scores[0], scores[1]


def test_bindings_that_leave_hook_a_method_are_dispatch() -> None:
    """Each body leaves ``hook`` a method (here or inherited), never data."""
    for body in (
        "hook = print\nhook = Other.run",
        "def _run(self) -> None:\n    pass\nalias = _run\nhook = alias",
        "hook = Other.run",
        '__slots__ = ("hook",)\n__slots__ = ("a", "b")',
        '__slots__ = ("hook", "a", "b")\ndel __slots__',
    ):
        with_call, without = _inherited(body)
        assert with_call == without, body


def test_a_receiver_that_is_not_this_instance_stores_nothing() -> None:
    """A nested function's own ``self``, or a bare instance annotation, is no store."""
    for extra in (
        "def inner(self) -> None:\n                    self.hook = print",
        "self.hook: Callable[[], None]",
    ):
        with_call, without = _inherited("", extra)
        assert with_call == without, extra


def test_a_closure_over_the_outer_self_still_stores() -> None:
    """A nested function without its own ``self`` writes the method's instance."""
    extra = "def inner() -> None:\n                    self.hook = print"
    with_call, without = _inherited("", extra)
    assert with_call < without


def test_a_functools_partial_binding_is_data_not_a_method() -> None:
    """``partial(f, ...)`` builds a callable object, not a method descriptor."""
    body = (
        "def _render(self) -> None:\n    pass\nhook = functools.partial(_render, None)"
    )
    with_call, without = _inherited(body)
    assert with_call < without


def test_disjoint_methods_score_incohesive() -> None:
    """Two methods that touch no shared ``self`` attribute score LCOM 1.0."""
    metrics = _score(
        """
        class Split:
            a: int = 1
            b: int = 2

            def reads_a(self) -> int:
                return self.a

            def reads_b(self) -> int:
                return self.b
        """
    )
    assert metrics["max_lcom"] == 1.0


def test_a_method_shares_the_fields_its_sibling_calls_reach() -> None:
    """A method uses the data of the methods of its own class that it calls.

    ``total`` names no field; it reads ``_a`` and ``_b`` through ``_left`` and
    ``_right``. ``report`` reaches them through ``total``. The three public
    methods and two helpers then share data in every pair but
    (``_left``, ``_right``): 1 of 10 pairs is disjoint.
    """
    metrics = _score(
        """
        class Sum:
            _a: int = 1
            _b: int = 2

            def total(self) -> int:
                return self._left() + self._right()

            def report(self) -> str:
                return str(self.total())

            def doubled(self) -> int:
                return 2 * self.total()

            def _left(self) -> int:
                return self._a

            def _right(self) -> int:
                return self._b
        """
    )
    assert metrics["max_lcom"] == 0.1


def test_a_property_read_reaches_the_fields_of_the_property() -> None:
    metrics = _score(
        """
        class Named:
            _first: str = "a"
            _last: str = "b"

            @property
            def full(self) -> str:
                return self._first + self._last

            def greeting(self) -> str:
                return "hello " + self.full

            def initial(self) -> str:
                return self._first[0]
        """
    )
    assert metrics["max_lcom"] == 0.0


def test_methods_that_call_each_other_in_a_cycle_are_read_once() -> None:
    metrics = _score(
        """
        class Loop:
            _n: int = 0

            def even(self, k: int) -> bool:
                return k == 0 or self.odd(k - 1)

            def odd(self, k: int) -> bool:
                return k != 0 and self.even(k - 1)

            def count(self) -> int:
                return self._n
        """
    )
    assert metrics["max_lcom"] == 1.0


def test_a_property_read_does_not_reach_the_fields_of_its_setter() -> None:
    """Reading ``self.level`` runs the getter, storing it runs the setter.

    ``shown`` reads the property and so shares ``_level`` with the getter and
    the setter; it does not reach ``_log``, which only the setter and
    ``history`` use. ``raised`` stores the property and reaches both.
    Disjoint pairs: (level getter, history) and (shown, history): 2 of 10.
    """
    metrics = _score(
        """
        class Gauge:
            _level: int = 0
            _log: tuple[int, ...] = ()

            @property
            def level(self) -> int:
                return self._level

            @level.setter
            def level(self, value: int) -> None:
                self._log = (*self._log, value)
                self._level = value

            def shown(self) -> str:
                return str(self.level)

            def raised(self) -> None:
                self.level = 1

            def history(self) -> tuple[int, ...]:
                return self._log
        """
    )
    assert metrics["max_lcom"] == 0.2


def test_a_call_on_another_receiver_reaches_no_method_of_this_class() -> None:
    """``self.load()`` inside a nested class is a call on that class's ``self``."""
    metrics = _score(
        """
        class Outer:
            _a: int = 1
            _b: int = 2

            def build(self) -> object:
                class Inner:
                    def go(self) -> object:
                        return self.load()

                return Inner()

            def load(self) -> int:
                return self._a

            def other(self) -> int:
                return self._b
        """
    )
    assert metrics["max_lcom"] == 1.0


def test_a_factory_class_method_gives_its_caller_no_fields() -> None:
    """A class method's local ``self`` is another object, not the caller."""
    metrics = _score(
        """
        class Pair:
            _a: int
            _b: int

            @classmethod
            def make(cls, a: int, b: int) -> "Pair":
                self = cls.__new__(cls)
                self._a = a
                self._b = b
                return self

            def left(self) -> int:
                return self._a

            def right(self) -> int:
                return self._b

            def fresh(self) -> "Pair":
                return self.make(1, 2)

            def fresh2(self) -> "Pair":
                return self.make(3, 4)
        """
    )
    assert metrics["max_lcom"] == 1.0


def test_a_method_defined_twice_is_reached_as_its_last_definition() -> None:
    """Only the last ``def f`` runs; ``g`` does not reach the first one's field.

    The four counted methods are both ``f``, ``g`` and ``h``. Only the first
    ``f`` and ``h`` share ``_a``: 5 of 6 pairs are disjoint.
    """
    metrics = _score(
        """
        class Twice:
            _a: int = 1

            def f(self) -> int:
                return self._a

            def f(self) -> int:
                return 1

            def g(self) -> int:
                return self.f()

            def h(self) -> int:
                return self._a
        """
    )
    assert metrics["max_lcom"] == 0.833


def test_methods_that_all_call_one_dispatcher_share_what_it_reaches() -> None:
    """A dispatcher every method calls, and that calls them back, joins them all.

    Each handler runs every other handler through ``_step``, so each one
    reaches all four fields. The score is 0 and that is the rule: methods that
    always run together use the same data.
    """
    metrics = _score(
        """
        class Machine:
            def _step(self) -> None:
                self.h1()
                self.h2()

            def h1(self) -> None:
                self._a = 1
                self._step()

            def h2(self) -> None:
                self._b = 1
                self._step()
        """
    )
    assert metrics["max_lcom"] == 0.0


def test_an_augmented_store_to_a_property_runs_its_getter_and_setter() -> None:
    """``self.level += 1`` reads ``_level`` (getter) and writes ``_log`` (setter).

    ``bump`` then shares a field with the getter, the setter and ``peek``;
    only the setter is disjoint from the getter and from ``peek``: 2 of 6.
    """
    metrics = _score(
        """
        class Gauge:
            _level: int = 0
            _log: tuple[int, ...] = ()

            @property
            def level(self) -> int:
                return self._level

            @level.setter
            def level(self, value: int) -> None:
                self._log = (value,)

            def bump(self) -> None:
                self.level += 1

            def peek(self) -> int:
                return self._level
        """
    )
    assert metrics["max_lcom"] == 0.333


def test_a_del_of_a_property_reaches_its_deleter() -> None:
    """``del self.slot`` runs the deleter, so ``clear`` shares ``_gone`` with it.

    Getter, deleter, ``clear`` and ``gone``: the getter is disjoint from the
    other three: 3 of 6.
    """
    metrics = _score(
        """
        class Box:
            _slot: int = 0
            _gone: bool = False

            @property
            def slot(self) -> int:
                return self._slot

            @slot.deleter
            def slot(self) -> None:
                self._gone = True

            def clear(self) -> None:
                del self.slot

            def gone(self) -> bool:
                return self._gone
        """
    )
    assert metrics["max_lcom"] == 0.5


def test_a_class_body_alias_of_a_method_is_not_followed() -> None:
    """``self.execute()`` reaches nothing, though ``execute`` is ``run``."""
    metrics = _score(
        """
        class Job:
            _a: int = 1

            def run(self) -> int:
                return self._a

            execute = run

            def go(self) -> int:
                return self.execute()
        """
    )
    assert metrics["max_lcom"] == 1.0


_UNPACKED = """
    class Scan:
        _config: str
        _path: str
        _rows: list[str]

        def __new__(cls, config: str, path: str) -> "Scan":
            self = super().__new__(cls)
            self._config = config
            self._path = path
            self._rows = []
            return self

        def where(self) -> str:
            return self._path

        def what(self) -> str:
            return self._config

        def count(self) -> int:
            return len(self._rows)
    """

_PACKED = """
    from dataclasses import dataclass

    @dataclass(frozen=True, slots=True)
    class _Settings:
        config: str
        path: str

    class Scan:
        _settings: _Settings
        _rows: list[str]

        def __new__(cls, config: str, path: str) -> "Scan":
            self = super().__new__(cls)
            self._settings = _Settings(config, path)
            self._rows = []
            return self

        def where(self) -> str:
            return self._settings.path

        def what(self) -> str:
            return self._settings.config

        def count(self) -> int:
            return len(self._rows)
    """


def test_fields_packed_into_a_private_bundle_score_as_the_fields() -> None:
    """Packing two fields into a private fields-only class hides nothing.

    ``where`` reads only the path and ``what`` only the config: they share no
    data, whether the two fields sit on the class or in ``_Settings``.
    """
    unpacked = _score(_UNPACKED)
    packed = _score(_PACKED)
    assert unpacked["max_lcom"] == 0.5
    assert packed["max_lcom"] == unpacked["max_lcom"]
    assert packed["avg_lcom"] == unpacked["avg_lcom"]


def test_a_bundle_used_whole_is_a_use_of_every_field_of_it() -> None:
    """A method that passes the bundle on shares data with each reader of it."""
    source = _PACKED.replace(
        "return len(self._rows)", "return len(str(self._settings))"
    )
    assert _score(source)["max_lcom"] == 0.167


def test_an_annotated_store_of_a_bundle_holds_it() -> None:
    """``self._settings: _Settings = _Settings(...)`` holds the bundle too."""
    source = _PACKED.replace("        _settings: _Settings\n", "").replace(
        "self._settings = _Settings(", "self._settings: _Settings = _Settings("
    )
    assert _score(source)["max_lcom"] == 0.5


def test_a_local_variable_of_the_bundle_s_type_is_not_a_field() -> None:
    """A local ``_other: _Settings`` does not make the field ``_other`` a bundle.

    ``where`` and ``what`` both read the one field ``_other`` and share it.
    """
    metrics = _score(
        """
        from dataclasses import dataclass

        @dataclass(frozen=True, slots=True)
        class _Settings:
            config: str
            path: str

        class Scan:
            _other: object

            def where(self) -> str:
                _other: _Settings = _Settings("", "")
                return self._other.path + _other.path

            def what(self) -> str:
                return self._other.config
        """
    )
    assert metrics["max_lcom"] == 0.0


def test_a_bundle_field_without_an_annotation_is_a_field_of_it() -> None:
    """``path = ""`` in the bundle is a field: reading it is not reading ``config``."""
    source = _PACKED.replace("        path: str\n", '        path = ""\n')
    assert _score(source)["max_lcom"] == 0.5


def test_a_class_level_name_of_a_bundle_is_a_field_of_it() -> None:
    """A ``ClassVar`` or a constant in the bundle is read as its own name.

    On the unpacked class ``self.path`` is a use of ``path`` whatever binds
    it, so reading it through the bundle is not a use of ``config``.
    """
    classvar = _PACKED.replace(
        "        path: str\n", '        path: ClassVar[str] = ""\n'
    )
    constants = _PACKED.replace("        path: str\n", '        path = ""\n').replace(
        "        config: str\n", '        config = ""\n'
    )
    assert _score(classvar)["max_lcom"] == 0.5
    assert _score(constants)["max_lcom"] == 0.5


_BUNDLE = """
    class _B:
        x: int
        y: int
"""

_NO_BUNDLE_HELD = """
    class C:
        def __init__(self, b):
            self._b = b

        def a(self):
            return self._b.x

        def b(self):
            return self._b.y
"""


@pytest.mark.parametrize(
    ("other", "score"),
    [
        # ``__init__``, ``a`` and ``b`` share ``_b``; ``m`` only writes the
        # nested ``Inner``'s ``_b``, so its 3 pairs of the 6 share nothing.
        (
            """
        def m(self):
            class Inner:
                def __init__(self):
                    self._b = _B(1, 2)
            return Inner()
        """,
            0.5,
        ),
        (
            """
        @staticmethod
        def m(self):
            self._b = _B(1, 2)
        """,
            0.0,
        ),
    ],
    ids=["nested class", "static method"],
)
def test_a_store_on_another_receiver_does_not_hold_a_bundle(
    other: str, score: float
) -> None:
    """A bundle stored on some other object's ``self`` is not this class's field."""
    source = textwrap.dedent(_BUNDLE) + textwrap.dedent(_NO_BUNDLE_HELD)
    source += textwrap.indent(textwrap.dedent(other), "    ")
    assert _score(source)["max_lcom"] == score


def test_a_bundle_inside_a_bundle_scores_as_the_fields() -> None:
    """Wrapping a bundle in a second one does not hide its fields again."""
    source = (
        _BUNDLE
        + """
    class _Outer:
        inner: _B

    class C:
        _b: _Outer

        def __new__(cls, x, y):
            self = super().__new__(cls)
            self._b = _Outer(_B(x, y))
            return self

        def a(self):
            return self._b.inner.x

        def b(self):
            return self._b.inner.y
    """
    )
    assert _score(source)["max_lcom"] == 0.333


@pytest.mark.parametrize("annotation", ["_B | None", "Final[_B]", '"_B"'])
def test_a_field_annotated_with_a_bundle_in_any_form_holds_it(annotation: str) -> None:
    """``F: _B | None`` holds the bundle as ``F: _B`` does."""
    source = (
        _BUNDLE
        + f"""
    class C:
        _b: {annotation}

        def __new__(cls, b):
            self = super().__new__(cls)
            self._b = b
            return self

        def a(self):
            return self._b.x

        def b(self):
            return self._b.y
    """
    )
    assert _score(source)["max_lcom"] == 0.333


def test_a_field_built_from_two_bundles_holds_the_fields_of_both() -> None:
    """A field one method fills with ``_B`` and another with ``_D`` holds both."""
    source = (
        _BUNDLE
        + """
    class _D:
        z: int

    class C:
        def first(self):
            self._b = _B(1, 2)

        def second(self):
            self._b = _D(3)

        def a(self):
            return self._b.x

        def b(self):
            return self._b.z
    """
    )
    assert _score(source)["max_lcom"] == 0.167


_HOLDER = """
    class C:
        def __new__(cls):
            self = super().__new__(cls)
            self._b = _B()
            return self

        def a(self):
            return self._b.x

        def b(self):
            return self._b.y
"""


@pytest.mark.parametrize(
    "module",
    [
        _BUNDLE + _HOLDER + "\n    _B = dict\n",
        _BUNDLE + _HOLDER + "\n    from other import _B\n",
        "\n    class _B(metaclass=Meta):\n        x: int\n        y: int\n" + _HOLDER,
    ],
    ids=["bound again", "imported again", "metaclass"],
)
def test_a_name_that_only_spells_like_a_bundle_is_not_one(module: str) -> None:
    """A name the module binds twice, or a class with a metaclass, is no bundle."""
    assert _score(module)["max_lcom"] == 0.0


def test_an_annotated_store_of_any_value_holds_the_bundle() -> None:
    """``self._b: _B = value`` holds the bundle though no call of it is stored."""
    source = (
        _BUNDLE
        + """
    class C:
        def __new__(cls, value):
            self = super().__new__(cls)
            self._b: _B = value
            return self

        def a(self):
            return self._b.x

        def b(self):
            return self._b.y
    """
    )
    assert _score(source)["max_lcom"] == 0.333
