"""``design check --base-ref`` blocks only on gate-capable rules (B4)."""

from __future__ import annotations

import sys
from pathlib import Path
from textwrap import indent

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
PRIMITIVE = "def pair(a: int, b: int, c: int) -> int:\n    return a + b + c\n"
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


def test_check_passes_when_a_class_under_an_if_becomes_misplaced(repo: Path) -> None:
    users = {f"{n}.py": SHOP.format(name=n.title()) for n in ("shop", "depot")}
    guarded = "import sys\n\nif sys.version_info >= (3, 13):\n" + indent(STOCK, "    ")
    seed(repo, {"stock.py": guarded, **users})
    write(repo, {"depot.py": "def _f(): return 1\n"})
    assert run(repo, "check") == 0


READER = (
    "class {name}:\n    def __init__(self, k):\n        self._k = k\n"
    "    def read(self, x):\n        y = x + self._k + {n}\n        return y * {n}\n"
)
NAMESPACE = (
    "class {name}:\n    def read(self, x):\n"
    "        y = x + {n}\n        return y * {n}\n"
)
IMPORTS = "from pkg.a import A\nfrom pkg.b import B\nfrom pkg.c import C\n"


def copies(text: str) -> dict[str, str]:
    return {f"{n.lower()}.py": text.format(name=n, n=i) for i, n in enumerate("ABC", 1)}


def test_a_near_copy_that_becomes_hollow_is_refused(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {**copies(READER), "u.py": IMPORTS + "ITEMS = [A(1), B(1), C(1)]\n"})
    used = "ITEMS = [B(1), C(1)]\n\n\ndef go(x):\n    return A(1).read(x)\n"
    write(repo, {"u.py": IMPORTS + used})
    assert run(repo, "check") == 1
    assert "(hollow-class, pkg.a, A)" in capsys.readouterr().err


def test_removing_the_other_copies_is_not_refused(repo: Path) -> None:
    seed(repo, {**copies(NAMESPACE), "u.py": IMPORTS + "ITEMS = [A(), B(), C()]\n"})
    write(
        repo, {"b.py": "", "c.py": "", "u.py": "from pkg.a import A\nITEMS = [A()]\n"}
    )
    assert run(repo, "check") == 0


def test_renaming_the_module_of_a_misplaced_class_is_not_refused(repo: Path) -> None:
    seed(repo, {"stock.py": STOCK, "shop.py": SHOP.format(name="Shop")})
    (repo / "pkg" / "stock.py").rename(repo / "pkg" / "store.py")
    shop = SHOP.format(name="Shop").replace("stock import", "store import")
    write(repo, {"shop.py": shop})
    assert run(repo, "check") == 0


def test_a_new_misplaced_class_is_not_excused_by_one_that_went_away(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shop = SHOP.format(name="Shop")
    seed(repo, {"stock.py": STOCK, "shop.py": shop})
    (repo / "pkg" / "stock.py").unlink()
    local = shop.replace("from pkg.stock import Stock\n", "").replace("Stock", "_Stock")
    other = STOCK.replace("append", "extend")
    depot = SHOP.format(name="Depot").replace("pkg.stock", "pkg.store")
    own = STOCK.replace("Stock", "_Stock")
    write(repo, {"shop.py": own + local, "store.py": other, "depot.py": depot})
    assert run(repo, "check") == 1
    assert "(misplaced-class, pkg.store, Stock)" in capsys.readouterr().err


def test_a_very_long_expression_does_not_stop_the_check(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {"model.py": PRIMITIVE})
    total = " + ".join(["1"] * 900)
    stock = STOCK + f"    def most(self):\n        return {total}\n"
    write(repo, {"stock.py": stock, "shop.py": SHOP.format(name="Shop")})
    limit = sys.getrecursionlimit()
    assert run(repo, "check") == 1
    assert "(misplaced-class, pkg.stock, Stock)" in capsys.readouterr().err
    assert sys.getrecursionlimit() == limit


def test_a_renamed_class_that_gained_a_decorator_is_new(repo: Path) -> None:
    seed(repo, {"stock.py": STOCK, "shop.py": SHOP.format(name="Shop")})
    (repo / "pkg" / "stock.py").unlink()
    shop = SHOP.format(name="Shop").replace("pkg.stock", "pkg.store")
    head = "def _kept(cls):\n    return cls\n\n\n@_kept\n"
    write(repo, {"store.py": head + STOCK, "shop.py": shop})
    assert run(repo, "check") == 1


def test_one_renamed_module_excuses_one_class(repo: Path) -> None:
    seed(repo, {"stock.py": STOCK, "shop.py": SHOP.format(name="Shop")})
    (repo / "pkg" / "stock.py").unlink()
    for new, user in (("store", "Shop"), ("shelf", "Depot")):
        text = SHOP.format(name=user).replace("pkg.stock", f"pkg.{new}")
        write(repo, {f"{new}.py": STOCK, f"{user.lower()}.py": text})
    assert run(repo, "check") == 1


def test_a_new_copy_is_refused_by_one_rule_only(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    two = {n: t for n, t in copies(NAMESPACE).items() if n != "c.py"}
    seed(repo, {**two, "u.py": "from pkg.a import A\nITEMS = [A()]\n"})
    write(repo, {"c.py": NAMESPACE.format(name="C", n=3)})
    assert run(repo, "check") == 1
    refused = capsys.readouterr().err
    assert refused.count("pkg.c, C") == 1
    assert "(near-copy, pkg.c, C)" in refused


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
        Rules.SPLIT_CLASS,
        Rules.PRIVATE_BUNDLE,
        Rules.NEAR_COPY,
        Rules.EMPTY_SUBCLASS,
        Rules.THIN_WRAPPER,
        Rules.MISPLACED_CLASS,
    } == Rules.GATE_CAPABLE


def test_check_passes_a_class_split_out_to_shorten_its_user(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shop = SHOP.format(name="Shop") + "".join(f"x{n} = {n}\n" for n in range(385))
    local = shop.replace("from pkg.stock import Stock\n", "").replace("Stock", "_Stock")
    seed(repo, {"shop.py": STOCK.replace("Stock", "_Stock") + local})
    write(repo, {"stock.py": STOCK, "shop.py": shop})
    assert run(repo, "check") == 0
    out = capsys.readouterr()
    assert "misplaced-class" not in out.out + out.err
