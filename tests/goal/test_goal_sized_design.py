"""Design findings with a limit are sized by it, and printed commands stay short."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.domain.metrics import Metric
from oo_ratchet.coupling.thresholds import COUPLING_METRICS
from oo_ratchet.oo.thresholds import OO_METRICS
from tests.layers_repo import PYPROJECT, LayersRepo

if TYPE_CHECKING:
    from pathlib import Path

HEAD = "from __future__ import annotations\n\n\n"
CAPS = '[tool.oo-ratchet.goal.design]\nrules = ["size-cap"]\nallow = 0\n'
ROOTS = '[tool.oo-ratchet]\nnamespace = "app"\nroots = ["src/app", "packages/*/app"]\n'
LAYERS = PYPROJECT + "\n[tool.oo-ratchet.goal.layers]\n"


def _wide(name: str, params: int) -> str:
    """Return a function one or more parameters over the limit of 5."""
    listed = ", ".join(f"p{n}: int" for n in range(params))
    return f"def {name}({listed}) -> None:\n    return None\n"


def _causes(
    repo: LayersRepo, out: pytest.CaptureFixture[str]
) -> list[dict[str, object]]:
    out.readouterr()
    dispatch(["goal", "show", str(repo.root / "src" / "app"), "--all", "--json"])
    found: list[dict[str, object]] = json.loads(out.readouterr().out)["next"]
    return found


def test_one_huge_module_outranks_several_small_overruns(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", CAPS)
    small = "\n\n".join(_wide(f"f{n}", 6) for n in range(3))
    repo.write("src/app/aa_small.py", HEAD + small)
    lines = "\n".join(f"X{n} = {n}" for n in range(1600))
    repo.write("src/app/zz_huge.py", f"{HEAD}{lines}\n")
    first, second = _causes(repo, capsys)
    assert "zz_huge" in str(first["id"])
    assert first["size"] == pytest.approx(3.0, abs=0.01)
    assert "aa_small" in str(second["id"])
    assert second["size"] == pytest.approx(0.6)


def test_a_problem_just_over_its_limit_never_shows_size_zero(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", CAPS)
    lines = "\n".join(f"X{n} = {n}" for n in range(400))
    repo.write("src/app/just_over.py", f"{HEAD}{lines}\n")
    (only,) = _causes(repo, capsys)
    assert only["size"] == 0.01


@pytest.mark.parametrize("metric", [*OO_METRICS.items, *COUPLING_METRICS.items])
def test_an_unmet_metric_always_has_a_size(metric: Metric) -> None:
    step = -0.004 if metric.op == ">=" else 0.004
    value = metric.target + step
    assert not metric.meets(value)
    assert metric.over(value) > 0


@pytest.fixture
def several_roots(repo: LayersRepo, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo.write("pyproject.toml", ROOTS + LAYERS)
    repo.write("packages/extra/app/wide.py", HEAD + _wide("f", 6))
    monkeypatch.chdir(repo.root)
    return repo.root


@pytest.mark.usefixtures("several_roots")
def test_configured_packages_are_not_repeated_in_the_command(
    capsys: pytest.CaptureFixture[str],
) -> None:
    capsys.readouterr()
    dispatch(["goal", "show", "--cause", "layers:edge:kernal:app.service"])
    assert "`oo-ratchet goal show`" in capsys.readouterr().err


def test_packages_named_on_the_command_line_are_printed_relative(
    several_roots: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (several_roots / "pyproject.toml").write_text(LAYERS)
    named = ["src/app", "packages/extra/app", "--namespace", "app"]
    capsys.readouterr()
    dispatch(["goal", "show", *named, "--cause", "layers:edge:kernal:app.service"])
    err = capsys.readouterr().err
    want = "`oo-ratchet goal show packages/extra/app src/app --namespace app`"
    assert want in err


@pytest.mark.parametrize("roots", ['["src/app", "old/*"]', '"src"'])
def test_settings_that_select_nothing_do_not_stop_a_named_source(
    repo: LayersRepo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    roots: str,
) -> None:
    stale = f'[tool.oo-ratchet]\nnamespace = "app"\nroots = {roots}\n\n'
    repo.write("pyproject.toml", stale + "[tool.oo-ratchet.goal.oo]\nallow = 0\n")
    repo.write("src/app/bare.py", "X = 1\n")
    monkeypatch.chdir(repo.root)
    capsys.readouterr()
    code = dispatch(["goal", "show", "src/app", "--namespace", "app"])
    captured = capsys.readouterr()
    assert "failed unexpectedly" not in captured.err
    assert code == 0
    assert "`oo-ratchet oo show src/app --namespace app`" in " ".join(
        captured.out.split()
    )
