"""A ``=name`` prefix claims one module and leaves what is under it alone."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.core.domain.declared_layers import DeclaredLayers
from oo_ratchet.core.domain.layer_config import LayerConfigError

if TYPE_CHECKING:
    from tests.conftest import GitSandbox


def _declared(**layers: list[str]) -> DeclaredLayers:
    return DeclaredLayers({name: {"prefixes": p} for name, p in layers.items()})


def test_an_exact_module_prefix_leaves_the_subpackages_unclaimed() -> None:
    config = _declared(root=["=plugins"])
    assert config.layer("app.plugins") == "root"
    assert config.layer("app.plugins.csv") is None


@pytest.mark.parametrize("rival", ["plugins", "plugins*"])
def test_the_exact_module_wins_over_a_prefix_of_equal_length(rival: str) -> None:
    for config in (
        _declared(root=["=plugins"], children=[rival]),
        _declared(children=[rival], root=["=plugins"]),
    ):
        assert config.layer("app.plugins") == "root"
        assert config.layer("app.plugins.csv") == "children"


@pytest.mark.parametrize("prefix", ["=", "=a*", "=a.", "==a", "a=b"])
def test_a_malformed_exact_module_prefix_is_refused(prefix: str) -> None:
    with pytest.raises(LayerConfigError, match="prefix"):
        _declared(a=[prefix])


def test_layers_show_holds_a_package_root_to_its_own_rule(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    files = {
        "pyproject.toml": (
            "[tool.oo-ratchet.layers.registry]\n"
            'prefixes = ["=plugins"]\nimports = []\n'
            "[tool.oo-ratchet.layers.plugin]\n"
            'prefixes = ["plugins"]\nimports = ["registry"]\n'
        ),
        "src/app/__init__.py": "",
        "src/app/plugins/__init__.py": "import app.plugins.csv\n",
        "src/app/plugins/csv.py": "import app.plugins\n",
    }
    for name, text in files.items():
        git_sandbox.write(name, text)
    monkeypatch.chdir(git_sandbox.root)

    assert main(["layers", "show", "src/app/"]) == 0
    out = capsys.readouterr().out
    assert "app.plugins -> app.plugins.csv" in out
    assert "app.plugins.csv -> app.plugins" not in out


@pytest.mark.parametrize("verb", [["layers", "check"], ["goal", "show"]])
def test_an_exact_module_prefix_that_names_no_module_is_reported(
    verb: list[str],
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The layer still claims another module, so only the typo itself can tell.
    files = {
        "pyproject.toml": (
            "[tool.oo-ratchet.layers.registry]\n"
            'prefixes = ["other", "=plugin"]\nimports = []\n'
            "[tool.oo-ratchet.layers.plugin]\n"
            'prefixes = ["plugins"]\nimports = []\n'
            "[tool.oo-ratchet.goal.layers]\nallow = 0\n"
        ),
        "src/app/__init__.py": "",
        "src/app/other.py": "",
        "src/app/plugins/__init__.py": "",
    }
    for name, text in files.items():
        git_sandbox.write(name, text)
    monkeypatch.chdir(git_sandbox.root)
    if verb[0] == "layers":
        assert main(["layers", "update", "src/app/"]) == 1
    capsys.readouterr()

    # The layers gate fails; goal only advises in this sample.
    if verb[0] == "goal":
        assert main([*verb, "src/app/", "--all"]) == 0
    else:
        assert main([*verb, "src/app/"]) == 1
    assert "'=plugin' matches no module" in capsys.readouterr().out


def test_goal_show_names_every_idle_prefix_and_says_what_to_correct(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    files = {
        "pyproject.toml": (
            "[tool.oo-ratchet.layers.registry]\n"
            'prefixes = ["other", "=plugin", "=plugns"]\nimports = []\n'
            "[tool.oo-ratchet.goal.layers]\nallow = 0\n"
        ),
        "src/app/__init__.py": "",
        "src/app/other.py": "",
    }
    for name, text in files.items():
        git_sandbox.write(name, text)
    monkeypatch.chdir(git_sandbox.root)

    main(["goal", "show", "src/app/", "--all"])
    out = " ".join(capsys.readouterr().out.split())
    assert "'=plugin' matches no module" in out
    assert "'=plugns' matches no module" in out
    assert "Correct or remove" in out
