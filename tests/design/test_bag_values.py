"""``stateless-function-bag`` leaves a class the tree receives as a value."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.design.test_stateless_layers import BAG, RATES, scan

LAYERS = ["domain/rates.py", "application.py", "adapters/rates.py", "entry.py"]
INNER = ["domain/rates.py", "application.py"]
IMPORT = "from pkg.domain.rates import Rates\n\n\n"
CALLED = "def spread(): return Rates.high() - Rates.low()\n"
PARAMETER = IMPORT + "def spread(rates: Rates): return rates.high() - rates.low()\n"

BOUND = (
    "class Rates:\n def low(self): return 5\n def high(self): return 20\n",
    "def spread(): return Rates().high() - Rates().low()\n",
)


@pytest.mark.parametrize("module", INNER)
def test_class_another_module_takes_as_a_parameter_is_not_reported(
    tmp_path: Path, module: str
) -> None:
    taker = PARAMETER.replace(
        "pkg.domain.rates", "pkg." + module.removesuffix(".py").replace("/", ".")
    )
    found = scan(tmp_path, {module: RATES, "bill.py": taker})
    assert found[BAG] == set()


@pytest.mark.parametrize(
    "use",
    [
        "def bill(): return charge(Rates)\n",
        "def bill(): return charge(rates=Rates())\n",
        "def bill(): return Rates\n",
        "def bill(): return Rates()\n",
        "def bill(): return [Rates()]\n",
        "class Bill:\n def keep(self): self._rates = Rates()\n",
        "class Bill:\n rates = Rates\n",
        "class Bill:\n _rates: Rates\n",
        "def bill() -> type[Rates]: ...\n",
        'def bill(rates: "Rates | None"): ...\n',
    ],
    ids=[
        "argument",
        "keyword",
        "returned-class",
        "returned-instance",
        "returned-in-list",
        "self-field",
        "class-field",
        "field-annotation",
        "return-annotation",
        "quoted-annotation",
    ],
)
def test_every_value_use_leaves_the_class_alone(tmp_path: Path, use: str) -> None:
    files = {"domain/rates.py": RATES, "application.py": IMPORT + use}
    assert scan(tmp_path, files)[BAG] == set()


@pytest.mark.parametrize(
    "files",
    [
        {
            "domain/__init__.py": "from .rates import Rates as Tariff\n",
            "application.py": "from pkg.domain import Tariff\n\n\n"
            "def bill(rates: Tariff): ...\n",
        },
        {
            "application.py": "import pkg.domain.rates as tariffs\n\n\n"
            "def bill(rates: tariffs.Rates): ...\n",
        },
        {
            "application.py": "from typing import TYPE_CHECKING\n\n"
            "if TYPE_CHECKING:\n from .domain.rates import Rates\n\n\n"
            'def bill(rates: "Rates"): ...\n',
        },
    ],
    ids=["re-export", "module-alias", "type-checking-import"],
)
def test_a_name_is_resolved_through_imports(
    tmp_path: Path, files: dict[str, str]
) -> None:
    assert scan(tmp_path, {"domain/rates.py": RATES, **files})[BAG] == set()


@pytest.mark.parametrize(
    "use",
    [
        "from elsewhere import Rates\n\n\ndef bill(rates: Rates): ...\n",
        "def bill(rates: Rates): ...\n",
        IMPORT + "def bill(Rates): return charge(Rates)\n",
        IMPORT + "def bill():\n Rates = 5\n return Rates\n",
        IMPORT + "Rates = None\n\n\ndef bill(rates: Rates): ...\n",
        IMPORT + "def bill(): return charge(Rates.low)\n",
        IMPORT + "def bill(): return charge(Rates.high())\n",
        IMPORT + "def bill(): return charge(Rates().low())\n",
        IMPORT + 'def bill(): return charge("Rates")\n',
    ],
    ids=[
        "third-party",
        "never-imported",
        "shadowing-parameter",
        "shadowing-local",
        "rebound-in-module",
        "method-passed",
        "result-passed",
        "built-result-passed",
        "string-argument",
    ],
)
def test_a_name_that_is_not_the_class_changes_nothing(tmp_path: Path, use: str) -> None:
    files = {"domain/rates.py": RATES, "application.py": use}
    assert scan(tmp_path, files)[BAG] == {"domain/rates.py:Rates"}


def test_a_mention_in_its_own_body_is_not_a_value_use(tmp_path: Path) -> None:
    own = RATES + ' @classmethod\n def made(cls) -> "Rates": return Rates()\n'
    assert scan(tmp_path, {"domain/rates.py": own})[BAG] == {"domain/rates.py:Rates"}


@pytest.mark.parametrize("module", LAYERS)
def test_class_only_called_is_reported_in_every_layer(
    tmp_path: Path, module: str
) -> None:
    found = scan(tmp_path, {module: RATES + CALLED})
    assert found[BAG] == {f"{module}:Rates"}


@pytest.mark.parametrize("module", LAYERS)
def test_class_only_built_and_called_is_reported_in_every_layer(
    tmp_path: Path, module: str
) -> None:
    found = scan(tmp_path, {module: "".join(BOUND)})
    assert found[BAG] == {f"{module}:Rates"}


def test_building_an_unrelated_class_of_the_name_changes_nothing(
    tmp_path: Path,
) -> None:
    other = "from elsewhere import Rates\n\n\n" + BOUND[1]
    found = scan(tmp_path, {"adapters/rates.py": BOUND[0], "adapters/bill.py": other})
    assert found[BAG] == set()


@pytest.mark.parametrize(
    "use",
    [
        'CODECS = {"rates": Rates}\n',
        'CODECS = {Rates: "rates"}\n',
        "CODECS = [Rates]\n",
        "CODECS = (Rates(),)\n",
        "CODECS: dict[str, object] = {'a': [Rates]}\n",
        'CODECS = {}\nCODECS["rates"] = Rates\n',
        "if True:\n CODECS = {Rates}\n",
        "class Bill:\n codecs = {'rates': Rates}\n",
        "def bill(codec=Rates): ...\n",
        "def bill(*, codecs=(Rates,)): ...\n",
    ],
    ids=[
        "dict-value",
        "dict-key",
        "list",
        "tuple",
        "annotated-nested",
        "item-store",
        "conditional-block",
        "class-level",
        "default",
        "keyword-default",
    ],
)
def test_class_held_in_a_container_or_default_is_not_reported(
    tmp_path: Path, use: str
) -> None:
    files = {"domain/rates.py": RATES, "application.py": IMPORT + use}
    assert scan(tmp_path, files)[BAG] == set()


@pytest.mark.parametrize(
    "use",
    [
        IMPORT + "codec = Rates\n",
        IMPORT + "def bill():\n codecs = [Rates]\n",
        IMPORT + "bill = lambda Rates: charge(Rates)\n",
    ],
    ids=["plain-variable", "local-container", "shadowing-lambda"],
)
def test_a_class_merely_named_in_a_variable_is_still_reported(
    tmp_path: Path, use: str
) -> None:
    files = {"domain/rates.py": RATES, "application.py": use}
    assert scan(tmp_path, files)[BAG] == {"domain/rates.py:Rates"}
