"""A stateless class in the adapters or entry layer: exempt only as a value."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.design_runs import design_json

RINGS = """[tool.oo-ratchet.layers]
entry = ["pkg", "pkg.entry"]
adapters = ["pkg.adapters", "pkg.adapters.*"]
application = ["pkg.application"]
domain = ["pkg.domain", "pkg.domain.*"]
"""
SINGLE = "stateless-single-method"
BAG = "stateless-function-bag"

TAX = "class Tax:\n @staticmethod\n def due(amount): return amount // 5\n"
CALLED = "def bill(amount): return amount + Tax.due(amount)\n"
RATES = (
    "class Rates:\n @staticmethod\n def low(): return 5\n"
    " @classmethod\n def high(cls): return 20\n"
)
REGISTERED = "class Tax:\n @app.command()\n def due(self, amount): return amount // 5\n"
BOUND = "class Tax:\n def due(self, amount): return amount // 5\n"
OWN = (
    "class Tax:\n @staticmethod\n def due(amount): return Tax._fifth(amount)\n"
    " @staticmethod\n def _fifth(amount): return amount // 5\n"
)
IMPORT = "from .tax import Tax\n\n\n"


def scan(tmp_path: Path, files: dict[str, str]) -> dict[str, set[str]]:
    """Return the stateless findings of ``files`` under the four layers.

    Each rule maps to the ``module:Class`` it reports.
    """
    root = tmp_path / "pkg"
    for name, text in {"__init__.py": "", **files}.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        (target.parent / "__init__.py").touch()
        target.write_text(text)
    (tmp_path / "pyproject.toml").write_text(RINGS)
    rows: list[dict[str, object]] = json.loads(design_json(root))["findings"]
    found: dict[str, set[str]] = {SINGLE: set(), BAG: set()}
    for row in rows:
        if row["rule"] in found:
            module = Path(str(row["path"])).relative_to(root).as_posix()
            found[str(row["rule"])].add(f"{module}:{row['symbol']}")
    return found


@pytest.mark.parametrize("module", ["adapters/tax.py", "entry.py"])
def test_class_only_called_is_reported_in_a_boundary_layer(
    tmp_path: Path, module: str
) -> None:
    found = scan(tmp_path, {module: TAX + CALLED})
    assert found == {SINGLE: {f"{module}:Tax"}, BAG: set()}


@pytest.mark.parametrize("module", ["adapters/tax.py", "entry.py"])
@pytest.mark.parametrize("source", [TAX, OWN, RATES], ids=["plain", "own", "bag"])
def test_class_named_nowhere_outside_its_body_keeps_the_exemption(
    tmp_path: Path, module: str, source: str
) -> None:
    assert scan(tmp_path, {module: source}) == {SINGLE: set(), BAG: set()}


def test_a_quoted_mention_inside_its_own_body_is_not_a_use_as_a_value(
    tmp_path: Path,
) -> None:
    source = TAX + ' @classmethod\n def _made(cls) -> "type[Tax]": return cls\n'
    found = scan(tmp_path, {"adapters/tax.py": source + CALLED})
    assert found[SINGLE] == {"adapters/tax.py:Tax"}


def test_a_string_that_is_no_expression_is_not_a_mention(tmp_path: Path) -> None:
    tail = CALLED + 'NOTE = "Tax is a fifth of the amount"\n'
    found = scan(tmp_path, {"adapters/tax.py": TAX + tail})
    assert found[SINGLE] == {"adapters/tax.py:Tax"}


def test_function_bag_never_used_as_a_value_is_reported(tmp_path: Path) -> None:
    tail = "def spread(): return Rates.high() - Rates.low()\n"
    found = scan(tmp_path, {"adapters/rates.py": RATES + tail})
    assert found == {SINGLE: set(), BAG: {"adapters/rates.py:Rates"}}


def test_class_called_only_from_another_module_is_reported(tmp_path: Path) -> None:
    files = {"adapters/tax.py": TAX, "adapters/bill.py": IMPORT + CALLED}
    assert scan(tmp_path, files)[SINGLE] == {"adapters/tax.py:Tax"}


def test_a_mention_inside_its_own_body_is_not_a_use_as_a_value(tmp_path: Path) -> None:
    found = scan(tmp_path, {"adapters/tax.py": OWN + CALLED})
    assert found[SINGLE] == {"adapters/tax.py:Tax"}


@pytest.mark.parametrize(
    "tail",
    [
        "def bill(amount, codec=Tax): return amount + codec.due(amount)\n",
        "def bill(amount): return charge(Tax, amount)\n",
        "codec = Tax\n",
        "def codec(): return Tax\n",
        "CODECS = {'tax': Tax}\n",
        "def bill(codec: type[Tax], amount): return codec.due(amount)\n",
        "def bill(codec: Tax, amount): return codec.due(amount)\n",
        "class Vat(Tax):\n rate = 20\n",
        "def bill(amount): return Tax().due(amount)\n",
        "def rule(): return Tax.due\n",
        CALLED + "def rule(): return Tax.due\n",
        CALLED + 'def charge(codec: "Tax", amount): return codec.due(amount)\n',
        CALLED + 'def charge(codec: "type[Tax]", amount): return codec.due(amount)\n',
        CALLED + '__all__ = ["Tax", "bill"]\n',
    ],
    ids=[
        "default",
        "argument",
        "assigned",
        "returned",
        "stored",
        "type-annotation",
        "annotation",
        "base-class",
        "instantiated",
        "method-read",
        "called-and-method-read",
        "quoted-annotation",
        "quoted-type-annotation",
        "listed-in-all",
    ],
)
def test_class_used_as_a_value_keeps_the_exemption(tmp_path: Path, tail: str) -> None:
    found = scan(tmp_path, {"adapters/tax.py": TAX + tail})
    assert found == {SINGLE: set(), BAG: set()}


def test_class_handed_on_by_another_module_keeps_the_exemption(tmp_path: Path) -> None:
    files = {"adapters/tax.py": TAX + CALLED, "entry.py": IMPORT + "codec = Tax\n"}
    assert scan(tmp_path, files)[SINGLE] == set()


def test_class_with_a_registering_decorator_keeps_the_exemption(tmp_path: Path) -> None:
    found = scan(tmp_path, {"entry.py": "app = object()\n" + REGISTERED})
    assert found == {SINGLE: set(), BAG: set()}


def test_call_of_a_method_that_takes_an_instance_keeps_the_exemption(
    tmp_path: Path,
) -> None:
    tail = "def bill(tax, amount): return Tax.due(tax, amount)\n"
    found = scan(tmp_path, {"adapters/tax.py": BOUND + tail})
    assert found == {SINGLE: set(), BAG: set()}


def test_a_name_two_classes_share_keeps_the_exemption(tmp_path: Path) -> None:
    files = {"adapters/tax.py": TAX + CALLED, "adapters/vat.py": TAX}
    assert scan(tmp_path, files)[SINGLE] == set()


@pytest.mark.parametrize("module", ["domain/tax.py", "application.py"])
@pytest.mark.parametrize("tail", [CALLED, "codec = Tax\n"], ids=["called", "value"])
def test_class_outside_the_boundary_layers_is_reported_as_before(
    tmp_path: Path, module: str, tail: str
) -> None:
    found = scan(tmp_path, {module: TAX + tail})
    assert found == {SINGLE: {f"{module}:Tax"}, BAG: set()}


@pytest.mark.parametrize(
    "decorator",
    ["@register", "@registry.add('tax')", "@final\n@plugins.hook"],
    ids=["name", "call", "second"],
)
def test_class_a_decorator_takes_is_used_as_a_value(
    tmp_path: Path, decorator: str
) -> None:
    source = f"{decorator}\n{TAX}{CALLED}"
    assert scan(tmp_path, {"adapters/tax.py": source})[SINGLE] == set()


@pytest.mark.parametrize(
    "decorator",
    ["@final", "@typing.final", "@runtime_checkable"],
    ids=["final", "typing-final", "runtime-checkable"],
)
def test_class_decorator_that_only_marks_it_is_no_use_as_a_value(
    tmp_path: Path, decorator: str
) -> None:
    source = f"{decorator}\n{TAX}{CALLED}"
    found = scan(tmp_path, {"adapters/tax.py": source})
    assert found[SINGLE] == {"adapters/tax.py:Tax"}


@pytest.mark.parametrize(
    "use",
    [
        "from .tax import Tax as T\n\n\ndef rate(): return charge(T, 5)\n",
        "from pkg.adapters.tax import Tax as T\n\n\nCODEC = T\n",
    ],
    ids=["passed", "assigned"],
)
def test_class_held_under_an_import_alias_is_used_as_a_value(
    tmp_path: Path, use: str
) -> None:
    files = {
        "adapters/tax.py": TAX,
        "adapters/bill.py": IMPORT + CALLED,
        "adapters/rate.py": use,
    }
    assert scan(tmp_path, files)[SINGLE] == set()


def test_an_import_alias_nothing_mentions_is_no_use_as_a_value(tmp_path: Path) -> None:
    files = {
        "adapters/tax.py": TAX,
        "adapters/bill.py": IMPORT + CALLED,
        "adapters/rate.py": "from .tax import Tax as T\n",
    }
    assert scan(tmp_path, files)[SINGLE] == {"adapters/tax.py:Tax"}


SPREAD = "def spread(): return Rates.high() - Rates.low()\n"


@pytest.mark.parametrize(
    "tail",
    [
        "def spread(rates=Rates): return rates.high()\n",
        "def spread(): return charge(Rates)\n",
        "def spread(): return charge(reader=Rates)\n",
        "def spread(): return charge(Rates())\n",
        "rates = Rates\n",
        "def rates(): return Rates\n",
        "RATES = {'all': Rates}\n",
        "def spread(rates: type[Rates]): return rates.high()\n",
        "def spread(rates: Rates): return rates.high()\n",
        'def spread(rates: "Rates"): return rates.high()\n',
        "def rates() -> Rates: return make()\n",
        "class Flat(Rates):\n level = 1\n",
    ],
    ids=[
        "default",
        "argument",
        "keyword",
        "instance-argument",
        "assigned",
        "returned",
        "stored",
        "type-annotation",
        "annotation",
        "quoted-annotation",
        "return-annotation",
        "base-class",
    ],
)
def test_function_bag_handed_to_other_code_is_an_object_in_every_layer(
    tmp_path: Path, tail: str
) -> None:
    """Code that takes the class or an instance of it holds an object (PL-2550)."""
    found = scan(tmp_path, {"domain/rates.py": RATES + SPREAD + tail})
    assert found[BAG] == set()


@pytest.mark.parametrize(
    "tail",
    [
        "",
        '__all__ = ["Rates", "spread"]\n',
        "def top(): return Rates().high()\n",
        "def rule(): return Rates.high\n",
        'NOTE = "Rates holds the two rates"\n',
    ],
    ids=["only-called", "listed-in-all", "built-and-called", "method-read", "string"],
)
def test_function_bag_nothing_takes_is_reported_in_the_domain(
    tmp_path: Path, tail: str
) -> None:
    found = scan(tmp_path, {"domain/rates.py": RATES + SPREAD + tail})
    assert found[BAG] == {"domain/rates.py:Rates"}
