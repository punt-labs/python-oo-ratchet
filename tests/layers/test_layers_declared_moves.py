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
        entry = repo.audit[-1]
        assert entry["removed"] == [KERNEL_VIOLATION]
        assert "config_change" not in entry
        assert entry["moved"] == {"app.kernel": ["kernel", "service"]}
        code, out = repo.run("--check")
        assert code == 1, out
        assert "FAIL: layer membership changed" in out
        assert (
            "module 'app.kernel' changed layer from 'kernel' to 'service'; "
            "it may now import service"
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
        assert (
            f"baselined edge {KERNEL_VIOLATION} no longer violates "
            "under the current layers"
        ) in out


class TestMoreImporters:
    """A move that lets more layers import the module is a policy change.

    ``helpers`` moves from ``service`` to ``kernel``: it may import less, but
    ``kernel`` may now import it, so a later ``kernel -> helpers`` import would
    never violate.
    """

    def test_check_fails_without_the_flag(self, repo: LayersRepo) -> None:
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
        assert code == 1, out
        assert (
            "module 'app.helpers' changed layer from 'service' to 'kernel'; "
            "layers that may now import it: kernel"
        ) in out
        assert repo.run("--check", "--allow-config-change")[0] == 0


class TestStricterMove:
    """A move to a layer that may import less and be imported by fewer passes."""

    def test_check_passes_without_the_flag(self, repo: LayersRepo) -> None:
        mutual = UTIL.replace(
            'imports = ["kernel", "service"]', 'imports = ["service"]'
        )
        repo.edit("kernel", "")
        repo.edit("paths", "")
        repo.edit("helpers", "")
        repo.edit("util", "")
        repo.write("pyproject.toml", UTIL)
        repo.adopt()
        repo.commit_as_origin_main()
        repo.write(
            "pyproject.toml",
            mutual.replace('["service", "helpers"]', '["service"]').replace(
                'prefixes = ["util"]', 'prefixes = ["util", "helpers"]'
            ),
        )
        code, out = repo.run("--check")
        assert code == 0, out
        assert "changed layer" not in out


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
            "module 'app.helpers' changed layer from 'service' to 'cli'; "
            "it may now import cli"
        ) in out
        assert repo.run("--check", "--allow-config-change")[0] == 0


class TestLayerSplit:
    """A split into a new layer with the same imports is a membership change."""

    def test_check_names_the_membership_change_not_a_widening(
        self, repo: LayersRepo
    ) -> None:
        repo.edit("kernel", "")
        _adopted_clean(repo)
        repo.write(
            "pyproject.toml",
            BASE + '\n[tool.oo-ratchet.layers.service_core]\nprefixes = ["helpers"]\n'
            'imports = ["kernel"]\n',
        )
        code, out = repo.run("--check")
        assert code == 1, out
        assert "widened" not in out
        assert "FAIL: layer membership changed" in out
        assert (
            "module 'app.helpers' changed layer from 'service' to 'service_core'"
        ) in out
        assert "is new to the table" not in out

    def test_a_split_layer_that_imports_more_than_its_source_is_named(
        self, repo: LayersRepo
    ) -> None:
        repo.edit("kernel", "")
        _adopted_clean(repo)
        repo.write(
            "pyproject.toml",
            BASE + '\n[tool.oo-ratchet.layers.service_core]\nprefixes = ["helpers"]\n'
            'imports = ["kernel", "cli"]\n',
        )
        code, out = repo.run("--check")
        assert code == 1, out
        assert "layer 'service_core' is new to the table and may import cli" in out


class TestNewLayer:
    """A layer new to the table that holds only new modules is a policy change."""

    def test_check_fails_when_it_imports_beyond_itself(self, repo: LayersRepo) -> None:
        repo.edit("kernel", "")
        _adopted_clean(repo)
        repo.edit("kernel_new", "import app.service\n")
        repo.write(
            "pyproject.toml",
            BASE.replace('prefixes = ["service"]', 'prefixes = ["service", "helpers"]')
            + '\n[tool.oo-ratchet.layers.free]\nprefixes = ["kernel_new"]\n'
            'imports = ["kernel", "service"]\n',
        )
        code, out = repo.run("--check")
        assert code == 1, out
        assert "FAIL: layer membership changed" in out
        assert (
            "layer 'free' is new to the table and may import kernel, service"
        ) in out
        assert repo.run("--check", "--allow-config-change")[0] == 0

    def test_check_passes_when_it_imports_only_itself(self, repo: LayersRepo) -> None:
        repo.edit("kernel", "")
        _adopted_clean(repo)
        repo.edit("kernel_new", "")
        repo.write(
            "pyproject.toml",
            BASE.replace('prefixes = ["service"]', 'prefixes = ["service", "helpers"]')
            + '\n[tool.oo-ratchet.layers.free]\nprefixes = ["kernel_new"]\n'
            "imports = []\n",
        )
        code, out = repo.run("--check")
        assert code == 0, out


class TestUpdateBase:
    """``--update --allow-config-change`` records moves against the merge base."""

    def test_unresolvable_base_is_refused_and_writes_nothing(
        self, repo: LayersRepo
    ) -> None:
        repo.edit("kernel", "")
        repo.commit()
        code, out = repo.run("--update", "--allow-config-change")
        assert code == 1, out
        assert "merge base" in out
        assert not repo.baseline.exists()


FOUR_RING = """\
[tool.oo-ratchet.layers]
entry = ["app.cli"]
adapters = ["app.service", "app.helpers"]
application = ["app.kernel"]
domain = ["app.paths"]
"""


class TestFourRingTargetMovedInward:
    """In the fixed form, moving the imported module inward can drop an edge."""

    def test_check_fails_without_the_flag(self, repo: LayersRepo) -> None:
        repo.edit("paths", "")
        repo.edit("helpers", "")
        repo.write("pyproject.toml", FOUR_RING)
        repo.adopt()
        repo.commit_as_origin_main()
        assert '"app.kernel"' in repo.baseline.read_text()
        repo.write(
            "pyproject.toml",
            FOUR_RING.replace(
                '["app.service", "app.helpers"]', '["app.helpers"]'
            ).replace('["app.kernel"]', '["app.kernel", "app.service"]'),
        )
        assert repo.run("--update")[0] == 0
        code, out = repo.run("--check")
        assert code == 1, out
        assert (
            f"baselined edge {KERNEL_VIOLATION} no longer violates "
            "under the current layers"
        ) in out
        assert "changed layer" not in out
        assert repo.run("--check", "--allow-config-change")[0] == 0


UTIL = """\
[tool.oo-ratchet.layers.kernel]
prefixes = ["kernel", "paths"]
imports = []

[tool.oo-ratchet.layers.service]
prefixes = ["service", "helpers"]
imports = ["kernel", "util"]

[tool.oo-ratchet.layers.util]
prefixes = ["util"]
imports = ["kernel", "service"]

[tool.oo-ratchet.layers.cli]
prefixes = ["cli"]
imports = ["kernel", "service"]
"""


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
