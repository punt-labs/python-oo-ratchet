"""Value uses ``stateless-function-bag`` must see, and must not overreach on."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.design.test_stateless_layers import BAG, RATES, scan

BOUND = "class Rates:\n def low(self): return 5\n def high(self): return 20\n"
IMPORT = "from pkg.domain.rates import Rates\n\n\n"
REPORTED = {"domain/rates.py:Rates"}


def test_building_one_of_two_same_named_classes_reports_neither(
    tmp_path: Path,
) -> None:
    files = {
        "adapters/a.py": BOUND,
        "adapters/b.py": BOUND,
        "adapters/c.py": "from .a import Rates\n\n\n"
        "def f(): return Rates().low() - Rates().high()\n",
    }
    assert scan(tmp_path, files)[BAG] == set()


def test_a_class_imported_inside_a_function_is_received(tmp_path: Path) -> None:
    use = "def bill():\n from pkg.domain.rates import Rates\n return charge(Rates())\n"
    files = {"domain/rates.py": RATES, "application.py": use}
    assert scan(tmp_path, files)[BAG] == set()


def test_a_class_imported_inside_a_function_and_only_called_is_reported(
    tmp_path: Path,
) -> None:
    use = "def bill():\n from pkg.adapters.rates import Rates\n return Rates().low()\n"
    files = {"adapters/rates.py": BOUND, "adapters/bill.py": use}
    assert scan(tmp_path, files)[BAG] == {"adapters/rates.py:Rates"}


@pytest.mark.parametrize(
    "files",
    [
        {
            "domain/__init__.py": "from .rates import *\n",
            "application.py": "from pkg.domain import Rates\n\n\n"
            "def bill(rates: Rates): ...\n",
        },
        {
            "application.py": "from pkg.domain.rates import *\n\n\n"
            "def bill(rates: Rates): ...\n",
        },
    ],
    ids=["re-export", "direct"],
)
def test_a_star_import_is_followed(tmp_path: Path, files: dict[str, str]) -> None:
    assert scan(tmp_path, {"domain/rates.py": RATES, **files})[BAG] == set()


@pytest.mark.parametrize(
    "use",
    [
        "class Bill:\n def keep(self): self._codecs['r'] = Rates()\n",
        "CODECS = {}\n\n\ndef reg(): CODECS['r'] = Rates\n",
        "def bill(self):\n self.a, self.b = Rates(), 1\n",
        "def bill(): return [Rates() for _ in range(3)]\n",
        "def bill(): return {n: Rates for n in range(3)}\n",
        "CODECS = [Rates for _ in range(2)]\n",
        "def bill(): charge(r := Rates())\n",
        "def bill(): return (r := Rates())\n",
        "def bill(): yield Rates()\n",
        "bill = lambda: Rates()\n",
        "CODECS = []\nCODECS += [Rates]\n",
        "CODECS = {}\nCODECS |= {'r': Rates}\n",
        "class Bill:\n if True:\n  codec = Rates\n",
        "class Bill:\n if True:\n  codec: Rates\n",
    ],
    ids=[
        "field-item",
        "module-item",
        "tuple-fields",
        "comprehension-instance",
        "dict-comprehension",
        "comprehension-class",
        "walrus-argument",
        "walrus-return",
        "yield",
        "lambda",
        "augmented-list",
        "augmented-dict",
        "class-store-under-if",
        "class-annotation-under-if",
    ],
)
def test_more_value_uses_leave_the_class_alone(tmp_path: Path, use: str) -> None:
    files = {"domain/rates.py": RATES, "application.py": IMPORT + use}
    assert scan(tmp_path, files)[BAG] == set()


@pytest.mark.parametrize(
    "use",
    [
        "def reg():\n codecs = {}\n codecs['r'] = Rates\n",
        "def reg(codecs): codecs['r'] = Rates\n",
        "def reg():\n codecs = []\n codecs += [Rates]\n",
    ],
    ids=["local-item", "parameter-item", "local-augmented"],
)
def test_a_store_in_a_local_container_is_still_reported(
    tmp_path: Path, use: str
) -> None:
    files = {"domain/rates.py": RATES, "application.py": IMPORT + use}
    assert scan(tmp_path, files)[BAG] == REPORTED
