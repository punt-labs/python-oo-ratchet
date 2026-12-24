"""Tests for the AST-based OO metric scorer.

Guards the PEP-570 fix: a positional-only receiver (`def m(self, x, /)`) must
count the same as the classic `def m(self, x)`, i.e. `self`/`cls` is subtracted
whether it lands in ``posonlyargs`` or ``args``.
"""

from __future__ import annotations

import ast

from oo_ratchet.oo.metrics import _count_classes, module_metrics


class TestAvgParamsReceiverSubtraction:
    """_avg_params subtracts the receiver from both arg positions."""

    def test_positional_only_self_matches_classic_self(self) -> None:
        posonly = module_metrics(
            "posonly.py",
            "class C:\n    def apply(self, program, /) -> None: ...\n",
        )
        classic = module_metrics(
            "classic.py",
            "class C:\n    def apply(self, program) -> None: ...\n",
        )
        assert posonly["avg_params"] == classic["avg_params"] == 1.0

    def test_positional_only_cls_is_subtracted(self) -> None:
        metrics = module_metrics(
            "cls.py",
            "class C:\n    def make(cls, spec, /) -> None: ...\n",
        )
        assert metrics["avg_params"] == 1.0

    def test_free_function_positional_only_arg_is_not_subtracted(self) -> None:
        metrics = module_metrics("free.py", "def f(value, /) -> None: ...\n")
        assert metrics["avg_params"] == 1.0

    def test_bare_receiver_only_counts_zero(self) -> None:
        metrics = module_metrics(
            "bare.py",
            "class C:\n    def apply(self, /) -> None: ...\n",
        )
        assert metrics["avg_params"] == 0.0


_PROTOCOL_TYPEDDICT = """from __future__ import annotations

from typing import Protocol, TypedDict


class Port(Protocol):
    def go(self) -> None: ...


class Row(TypedDict):
    x: int


class Real:
    _a: int

    def __new__(cls) -> "Real":
        self = super().__new__(cls)
        self._a = 1
        return self
"""

_DATACLASS_AND_INIT = """from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Value:
    x: int


class Classic:
    def __init__(self) -> None:
        self._y = 1
"""

_ENCAPSULATION = """class C:
    def __new__(cls):
        self = super().__new__(cls)
        self._priv = 1
        self.pub = 2
        return self
"""

_BRANCHY = """def f(x):
    if x > 0:
        if x > 10:
            return 1
        return 2
    return 3
"""


class TestClassCounting:
    """_count_classes excludes Protocol and TypedDict definitions."""

    def test_protocol_and_typeddict_excluded(self) -> None:
        tree = ast.parse(_PROTOCOL_TYPEDDICT)
        assert _count_classes(tree) == 1  # only Real

    def test_class_to_func_ratio_half(self) -> None:
        src = "class A:\n    _x: int\n\n\ndef g() -> None: ...\n"
        assert module_metrics("m.py", src)["class_to_func_ratio"] == 0.5


class TestInitAndDataclass:
    """__init__ counts only in non-dataclass classes."""

    def test_dataclass_init_not_counted(self) -> None:
        metrics = module_metrics("m.py", _DATACLASS_AND_INIT)
        assert metrics["init_violations"] == 1  # Classic only; Value is a dataclass


class TestEncapsulation:
    """encapsulation_ratio and public-attr counting."""

    def test_ratio_and_public_count(self) -> None:
        metrics = module_metrics("m.py", _ENCAPSULATION)
        assert metrics["encapsulation_ratio"] == 0.5
        assert metrics["public_attr_violations"] == 1


class TestComplexity:
    """Cyclomatic complexity over nested branches."""

    def test_max_and_avg_complexity(self) -> None:
        metrics = module_metrics("m.py", _BRANCHY)
        assert metrics["max_complexity"] == 3  # 1 + two nested ifs
        assert metrics["avg_complexity"] == 3.0  # single function


class TestModuleShape:
    """future-annotations detection and module size."""

    def test_future_annotations_present(self) -> None:
        src = "from __future__ import annotations\n\n\nclass A:\n    _x: int\n"
        assert module_metrics("m.py", src)["future_annotations"] == 1

    def test_future_annotations_absent(self) -> None:
        metrics = module_metrics("m.py", "class A:\n    _x: int\n")
        assert metrics["future_annotations"] == 0

    def test_module_size_counts_nonblank_lines(self) -> None:
        src = "from __future__ import annotations\n\n\nclass A:\n    _x: int\n"
        assert module_metrics("m.py", src)["module_size"] == 3
