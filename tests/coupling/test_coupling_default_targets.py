"""The coupling defaults fit what a file is for.

A package ``__init__.py`` that only lists the package's names, and a module of
the entry ring that wires the program together, import and expose more than an
ordinary module. One class is held to one cohesion limit, not two.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.coupling.config import CouplingConfig
from oo_ratchet.coupling.thresholds import COUPLING_METRICS
from oo_ratchet.coupling.trees import score_path

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.coupling.scorer import CouplingScorer

SIBLINGS = tuple(f"m{n:02d}" for n in range(30))


def _package(root: Path) -> Path:
    package = root / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    for sibling in SIBLINGS:
        (package / f"{sibling}.py").write_text(f"{sibling.upper()} = 1\n")
    return package


def _listing(imports: int) -> str:
    lines = [f"from .{name} import {name.upper()}" for name in SIBLINGS[:imports]]
    names = ", ".join(f'"{name.upper()}"' for name in SIBLINGS[:imports])
    return "\n".join(lines) + f"\n\n__all__ = [{names}]\n"


def _scored(root: Path) -> CouplingScorer:
    return score_path(root / "src" / "pkg", root, CouplingConfig.load(root))


def _meets(scorer: CouplingScorer, path: str, metric: str) -> bool:
    row = next(r for r in scorer.results if r["file"] == path)
    return scorer.targets.for_path(path).metric(metric).meets(float(row[metric]))


class TestAPackageListing:
    def test_an_init_that_only_lists_names_may_list_many(self, tmp_path: Path) -> None:
        package = _package(tmp_path)
        (package / "api").mkdir()
        (package / "api" / "__init__.py").write_text(
            _listing(30).replace("from .", "from ..")
        )
        scorer = _scored(tmp_path)
        path = "src/pkg/api/__init__.py"
        assert _meets(scorer, path, "public_names")
        assert _meets(scorer, path, "efferent_coupling")
        assert scorer.grades["public_names"] == "PASS"
        assert scorer.grades["efferent_coupling"] == "PASS"

    def test_an_init_with_code_of_its_own_keeps_the_ordinary_limits(
        self, tmp_path: Path
    ) -> None:
        package = _package(tmp_path)
        (package / "api").mkdir()
        body = _listing(30).replace("from .", "from ..")
        (package / "api" / "__init__.py").write_text(
            body + "\n\ndef build():\n    return 1\n"
        )
        scorer = _scored(tmp_path)
        path = "src/pkg/api/__init__.py"
        assert not _meets(scorer, path, "public_names")
        assert not _meets(scorer, path, "efferent_coupling")

    def test_an_init_that_computes_its_names_keeps_the_ordinary_limits(
        self, tmp_path: Path
    ) -> None:
        package = _package(tmp_path)
        (package / "api").mkdir()
        body = _listing(30).replace("from .", "from ..")
        (package / "api" / "__init__.py").write_text(
            body + "\n__all__ = sorted(set(__all__))\n"
        )
        scorer = _scored(tmp_path)
        path = "src/pkg/api/__init__.py"
        assert not _meets(scorer, path, "public_names")
        assert not _meets(scorer, path, "efferent_coupling")

    def test_a_module_that_is_not_an_init_keeps_them_too(self, tmp_path: Path) -> None:
        package = _package(tmp_path)
        (package / "names.py").write_text(_listing(30))
        scorer = _scored(tmp_path)
        assert not _meets(scorer, "src/pkg/names.py", "public_names")
        assert not _meets(scorer, "src/pkg/names.py", "efferent_coupling")


LAYERS = '[tool.oo-ratchet.layers]\nentry = ["pkg.wiring"]\ndomain = ["pkg.*"]\n'


def _importer(count: int) -> str:
    return "from . import " + ", ".join(SIBLINGS[:count]) + "\n"


class TestAModuleOfTheEntryRing:
    def test_it_may_import_twenty_modules(self, tmp_path: Path) -> None:
        package = _package(tmp_path)
        (tmp_path / "pyproject.toml").write_text(LAYERS)
        (package / "wiring.py").write_text(_importer(20))
        assert _meets(_scored(tmp_path), "src/pkg/wiring.py", "efferent_coupling")

    def test_it_may_not_import_twenty_one(self, tmp_path: Path) -> None:
        package = _package(tmp_path)
        (tmp_path / "pyproject.toml").write_text(LAYERS)
        (package / "wiring.py").write_text(_importer(21))
        assert not _meets(_scored(tmp_path), "src/pkg/wiring.py", "efferent_coupling")

    def test_a_module_of_another_ring_keeps_the_ordinary_limit(
        self, tmp_path: Path
    ) -> None:
        package = _package(tmp_path)
        (tmp_path / "pyproject.toml").write_text(LAYERS)
        (package / "other.py").write_text(_importer(11))
        assert not _meets(_scored(tmp_path), "src/pkg/other.py", "efferent_coupling")

    def test_without_a_layers_table_no_module_is_in_it(self, tmp_path: Path) -> None:
        package = _package(tmp_path)
        (package / "wiring.py").write_text(_importer(11))
        assert not _meets(_scored(tmp_path), "src/pkg/wiring.py", "efferent_coupling")

    def test_a_cap_still_wins(self, tmp_path: Path) -> None:
        package = _package(tmp_path)
        caps = '[tool.oo-ratchet.coupling.caps]\n"src/pkg/wiring.py" = '
        (tmp_path / "pyproject.toml").write_text(
            LAYERS + caps + "{ efferent_coupling = 12 }\n"
        )
        (package / "wiring.py").write_text(_importer(13))
        assert not _meets(_scored(tmp_path), "src/pkg/wiring.py", "efferent_coupling")

    def test_the_main_module_has_the_same_limit(self, tmp_path: Path) -> None:
        package = _package(tmp_path)
        (package / "__main__.py").write_text(_importer(20))
        assert _meets(_scored(tmp_path), "src/pkg/__main__.py", "efferent_coupling")


def _klass(shared: int, lone: int) -> str:
    together = [
        f"    def s{n}(self) -> int:\n        return self._a\n" for n in range(shared)
    ]
    apart = [
        f"    def l{n}(self) -> int:\n        return self._f{n}\n" for n in range(lone)
    ]
    return "class Subject:\n" + "\n".join(together + apart)


class TestOneClassHasOneCohesionLimit:
    def test_both_cohesion_targets_are_the_same(self) -> None:
        worst = COUPLING_METRICS.metric("max_lcom")
        average = COUPLING_METRICS.metric("avg_lcom")
        assert average.target == worst.target == 0.8

    def test_a_lone_class_under_the_class_limit_meets_every_target(
        self, tmp_path: Path
    ) -> None:
        package = _package(tmp_path)
        (package / "shape.py").write_text(_klass(3, 2))
        scorer = _scored(tmp_path)
        row = next(r for r in scorer.results if r["file"] == "src/pkg/shape.py")
        assert row["max_lcom"] == row["avg_lcom"] == 0.7
        assert _meets(scorer, "src/pkg/shape.py", "max_lcom")
        assert _meets(scorer, "src/pkg/shape.py", "avg_lcom")
