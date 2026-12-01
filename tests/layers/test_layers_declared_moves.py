"""A module relabelled into another declared layer is a policy change (PL-1388).

Biff moved ``talk_types`` from its ``wire`` layer to ``engine``: the edge
``talk_types -> tty`` stopped violating, ``--update`` dropped it, and ``--check``
passed with no flag. These tests rebuild that relabel in the small ``app``
package: ``app.kernel`` (layer ``kernel``, imports nothing) imports
``app.service``, a baselined edge.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.layers_repo import KERNEL_VIOLATION

if TYPE_CHECKING:
    from tests.layers_repo import LayersRepo

BASE = """\
[tool.oo-ratchet.layers.kernel]
prefixes = ["kernel", "paths"]
imports = []

[tool.oo-ratchet.layers.service]
prefixes = ["service"]
imports = ["kernel"]

[tool.oo-ratchet.layers.cli]
prefixes = ["cli"]
imports = ["kernel", "service"]
"""

KERNEL_TO_SERVICE = """\
[tool.oo-ratchet.layers.kernel]
prefixes = ["paths"]
imports = []

[tool.oo-ratchet.layers.service]
prefixes = ["service", "kernel"]
imports = ["kernel"]

[tool.oo-ratchet.layers.cli]
prefixes = ["cli"]
imports = ["kernel", "service"]
"""

SERVICE_TO_KERNEL = """\
[tool.oo-ratchet.layers.kernel]
prefixes = ["kernel", "paths", "service"]
imports = []

[tool.oo-ratchet.layers.service]
prefixes = ["helpers"]
imports = ["kernel"]

[tool.oo-ratchet.layers.cli]
prefixes = ["cli"]
imports = ["kernel", "service"]
"""


def _adopted(repo: LayersRepo) -> None:
    """Commit the kernel-to-service edge, baselined, as ``origin/main``."""
    _adopted_clean(repo)
    assert '"app.kernel"' in repo.baseline.read_text()


class TestRelabelThatDropsAnEdge:
    """Moving the importing module to a layer that may import its target."""

    def test_update_then_check_fails_without_the_flag(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write(
            "pyproject.toml",
            KERNEL_TO_SERVICE.replace(
                'prefixes = ["service", "kernel"]',
                'prefixes = ["service", "kernel", "helpers"]',
            ),
        )
        code, out = repo.run("--update")
        assert code == 0, out
        assert '"app.kernel"' not in repo.baseline.read_text()
        code, out = repo.run("--check")
        assert code == 1, out
        assert (
            "module 'app.kernel' moved from layer 'kernel' to 'service', "
            "which may import service"
        ) in out
        assert f"baselined edge {KERNEL_VIOLATION} no longer violates" in out
        assert "--allow-config-change" in out

    def test_check_passes_with_the_flag(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write(
            "pyproject.toml",
            KERNEL_TO_SERVICE.replace(
                'prefixes = ["service", "kernel"]',
                'prefixes = ["service", "kernel", "helpers"]',
            ),
        )
        assert repo.run("--update", "--allow-config-change")[0] == 0
        assert repo.audit[-1]["config_change"] is True
        assert repo.audit[-1]["moved"] == {"app.kernel": ["kernel", "service"]}
        code, out = repo.run("--check", "--allow-config-change")
        assert code == 0, out


class TestRelabelOfTheTarget:
    """Moving the imported module into the importer's layer drops the edge."""

    def test_check_fails_without_the_flag(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", SERVICE_TO_KERNEL)
        assert repo.run("--update")[0] == 0
        code, out = repo.run("--check")
        assert code == 1, out
        assert KERNEL_VIOLATION in out


class TestStricterMove:
    """A move to a layer that may import a subset of the old layer's imports."""

    def test_check_passes_without_the_flag(self, repo: LayersRepo) -> None:
        repo.edit("kernel", "")
        _adopted_clean(repo)
        repo.write(
            "pyproject.toml",
            BASE.replace(
                'prefixes = ["kernel", "paths"]',
                'prefixes = ["kernel", "paths", "helpers"]',
            ),
        )
        code, out = repo.run("--check")
        assert code == 0, out
        assert "moved" not in out


class TestPermissiveMove:
    """A move to a layer that may import more fails even when no edge drops."""

    def test_check_fails_without_the_flag(self, repo: LayersRepo) -> None:
        repo.edit("kernel", "")
        _adopted_clean(repo)
        repo.write(
            "pyproject.toml",
            BASE.replace('prefixes = ["cli"]', 'prefixes = ["cli", "helpers"]'),
        )
        code, out = repo.run("--check")
        assert code == 1, out
        assert (
            "module 'app.helpers' moved from layer 'service' to 'cli', "
            "which may import cli"
        ) in out
        assert repo.run("--check", "--allow-config-change")[0] == 0


def _adopted_clean(repo: LayersRepo) -> None:
    """Commit the package with ``paths`` in ``kernel``, ``helpers`` in ``service``."""
    repo.edit("paths", "")
    repo.edit("helpers", "")
    repo.write(
        "pyproject.toml",
        BASE.replace('prefixes = ["service"]', 'prefixes = ["service", "helpers"]'),
    )
    repo.adopt()
    repo.commit_as_origin_main()
