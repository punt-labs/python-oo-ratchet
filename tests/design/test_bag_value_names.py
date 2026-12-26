"""Names that only look like a class must not quiet ``stateless-function-bag``."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.design.test_stateless_layers import BAG, RATES, scan

IMPORT = "from pkg.domain.rates import Rates\n\n\n"
REPORTED = {"domain/rates.py:Rates"}


def under_application(tmp_path: Path, use: str) -> set[str]:
    """Return the bags reported when ``application.py`` is ``use``."""
    return scan(tmp_path, {"domain/rates.py": RATES, "application.py": use})[BAG]


def test_building_through_a_renamed_import_is_a_call(tmp_path: Path) -> None:
    files = {
        "adapters/a.py": "class Rates:\n def low(self): return 5\n"
        " def high(self): return 20\n",
        "adapters/c.py": "from .a import Rates as R\n\n\n"
        "def f(): return R().low() - R().high()\n",
    }
    assert scan(tmp_path, files)[BAG] == {"adapters/a.py:Rates"}


@pytest.mark.parametrize(
    "use",
    [
        "class Bill:\n class Rates: ...\n default = Rates\n",
        "class Bill:\n Rates = 5\n other = Rates\n",
        "class Bill:\n Rates = None\n def f(self, r=Rates): ...\n",
        "def bill[Rates](x: Rates): ...\n",
        "class Bill[Rates]:\n x: Rates\n",
        "class Bill[Rates]:\n def f(self, x: Rates): ...\n",
        "def bill(k: Rates.Mode): ...\n",
        'def bill(k: Literal["Rates"]): ...\n',
        'def bill(k: typing.Literal["x", "Rates"]): ...\n',
        'def bill(k: Annotated[int, "Rates"]): ...\n',
        "def bill(k: Annotated[int, Rates]): ...\n",
        "def bill(k: Annotated[int, Rates.low()]): ...\n",
        "def bill(k: Annotated[int, check(Rates)]): ...\n",
    ],
    ids=[
        "nested-class",
        "class-name",
        "class-name-in-default",
        "function-type-parameter",
        "class-type-parameter",
        "class-type-parameter-in-method",
        "attribute-of-the-class",
        "literal",
        "typing-literal",
        "annotated-string",
        "annotated-metadata",
        "annotated-call",
        "call-in-annotation",
    ],
)
def test_a_name_that_is_not_the_class_is_still_reported(
    tmp_path: Path, use: str
) -> None:
    assert under_application(tmp_path, IMPORT + use) == REPORTED


@pytest.mark.parametrize(
    "use",
    [
        "class Bill:\n Rates = 5\n def f(self): return Rates\n",
        "def bill[R: Rates](rates: R): ...\n",
        "class Bill[R: Rates]: ...\n",
        'def bill(k: Annotated[Rates, "x"]): ...\n',
        "def bill(k: dict[str, type[Rates]]): ...\n",
        "def reads():\n global Rates\n return charge(Rates)\n",
    ],
    ids=[
        "method-body",
        "function-bound",
        "class-bound",
        "annotated-type",
        "nested-generic",
        "global-only-read",
    ],
)
def test_a_name_that_is_the_class_leaves_it_alone(tmp_path: Path, use: str) -> None:
    assert under_application(tmp_path, IMPORT + use) == set()


@pytest.mark.parametrize(
    "use",
    [IMPORT + "def bill(rates: Rates): ...\n", "def bill(): return 0\n"],
    ids=["read-elsewhere", "read-nowhere-else"],
)
def test_a_name_rebound_through_global_is_not_resolved(
    tmp_path: Path, use: str
) -> None:
    own = RATES + "def reset():\n global Rates\n Rates = 3\n"
    own += "def take(rates: Rates): ...\n"
    files = {"domain/rates.py": own, "application.py": use}
    assert scan(tmp_path, files)[BAG] == REPORTED
