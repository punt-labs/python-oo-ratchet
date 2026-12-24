"""``design check --base-ref`` blocks only on gate-capable rules (B4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.core.domain.findings import Rules
from tests.design.test_design_shadow import repo as repo
from tests.design.test_design_shadow import seed, write

WRAPPED = (
    "class Slug:\n    @staticmethod\n    def of(text: str) -> str:\n"
    "        return text\n"
)
LONG = "x = 0\n" * 401
ONE_CALL = (
    "class Price:\n    def __init__(self, items):\n        self._items = items\n"
    "    def total(self, tax):\n        return sum(self._items) + tax\n\n"
    "def bill(items):\n    return Price(items).total(2)\n"
)
KEPT = ONE_CALL + "\ndef price(items):\n    return Price(items)\n"
BUNDLE = (
    "from dataclasses import dataclass\n\n"
    "@dataclass(frozen=True)\nclass _Settings:\n    config: int\n    path: str\n\n"
    "class Scan:\n    _settings: _Settings\n"
    "    def __init__(self):\n        self._settings = _Settings(1, 'a')\n"
    "    def config(self):\n        return self._settings.config\n"
    "    def path(self):\n        return self._settings.path\n"
)
STOCK = (
    "class Stock:\n    def __init__(self):\n        self._items = []\n"
    "    def add(self, item):\n        self._items.append(item)\n"
    "    def total(self):\n        return sum(self._items)\n"
)
SHOP = (
    "from pkg.stock import Stock\n\n\n"
    "class {name}:\n    def __init__(self):\n        self._stock = Stock()\n"
    "    def buy(self, item):\n        self._stock.add(item)\n"
    "        return self._stock.total()\n"
    "    def owed(self):\n        return self._stock.total() * 2\n"
)
PRIMITIVE = "def pair(a: int, b: int) -> int:\n    return a + b\n"
ARGS = ("--base-ref", "base")


def run(repo: Path, verb: str) -> int:
    return main(["design", verb, str(repo / "pkg"), *ARGS])


@pytest.mark.parametrize(
    ("after", "rule"),
    [
        (WRAPPED, Rules.STATELESS_SINGLE),
        (LONG, Rules.SIZE_CAP),
        (ONE_CALL, Rules.HOLLOW_CLASS),
        (BUNDLE, Rules.PRIVATE_BUNDLE),
    ],
)
def test_check_exits_one_on_an_added_gate_capable_key(
    repo: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    after: str,
    rule: str,
) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    seed(repo, {"model.py": "def _f(): return 1\n"})
    write(repo, {"model.py": after})
    assert run(repo, "check") == 1
    captured = capsys.readouterr()
    assert f"({rule}, pkg.model" in captured.err
    assert captured.err.startswith(
        "oo-ratchet design check: 1 added gate-capable finding(s):"
    )
    assert "would-fail" in captured.out


def test_check_refuses_a_change_that_adds_a_misplaced_class(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {"shop.py": "def _f(): return 1\n"})
    write(repo, {"stock.py": STOCK, "shop.py": SHOP.format(name="Shop")})
    assert run(repo, "check") == 1
    assert "(misplaced-class, pkg.stock, Stock)" in capsys.readouterr().err


def test_check_passes_when_an_existing_class_becomes_misplaced(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    users = {f"{n}.py": SHOP.format(name=n.title()) for n in ("shop", "depot")}
    seed(repo, {"stock.py": STOCK, **users})
    write(repo, {"depot.py": "def _f(): return 1\n"})
    assert run(repo, "check") == 0
    out = capsys.readouterr()
    assert "misplaced-class" not in out.out + out.err


def test_diff_with_the_same_key_still_exits_zero(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {"model.py": "def _f(): return 1\n"})
    write(repo, {"model.py": WRAPPED})
    assert run(repo, "diff") == 0
    assert not capsys.readouterr().err


def test_check_ignores_added_keys_of_advisory_rules(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {"model.py": "def _f(): return 1\n"})
    write(repo, {"model.py": PRIMITIVE})
    assert run(repo, "check") == 0
    output = capsys.readouterr()
    assert "would-fail: tier1" in output.out
    assert not output.err


def test_check_passes_a_one_method_class_that_is_kept(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {"model.py": "def _f(): return 1\n"})
    write(repo, {"model.py": KEPT})
    assert run(repo, "check") == 0
    assert not capsys.readouterr().err


def test_check_passes_when_nothing_is_added(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {"model.py": WRAPPED})
    assert run(repo, "check") == 0
    assert not capsys.readouterr().err


def test_check_needs_base_ref(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed(repo, {"model.py": WRAPPED})
    assert main(["design", "check", str(repo / "pkg")]) == 2
    output = capsys.readouterr()
    assert not output.out
    assert "Missing option '--base-ref'" in output.err


def test_gate_capable_rules_are_documented_design_rules() -> None:
    assert set(Rules.ordered()) >= Rules.GATE_CAPABLE
    assert {
        Rules.LAYER_IMPORT,
        Rules.SIZE_CAP,
        Rules.THICK_ENTRY,
        Rules.UNLAYERED_MODULE,
        Rules.STATELESS_SINGLE,
        Rules.HOLLOW_CLASS,
        Rules.PRIVATE_BUNDLE,
        Rules.NEAR_COPY,
        Rules.MISPLACED_CLASS,
    } == Rules.GATE_CAPABLE
