"""A reviewed policy tightening records the imports it newly condemns (PL-1902).

The base policy lets ``service`` import ``cli``; the base code does (an allowed
import). The change removes that permission and edits no source, so the stricter
policy condemns an import that already existed. ``--allow-config-change`` lets
the baseline take exactly such rows: imports in the base code, allowed by the
base policy, condemned by the current one. Anything else still fails.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tests.layers_repo import LayersRepo

BASE_POLICY = """\
[tool.oo-ratchet.layers.kernel]
prefixes = ["kernel"]
imports = []

[tool.oo-ratchet.layers.service]
prefixes = ["service"]
imports = ["kernel", "cli"]

[tool.oo-ratchet.layers.cli]
prefixes = ["cli"]
imports = ["kernel", "service"]
"""
TIGHTER_POLICY = BASE_POLICY.replace(
    'imports = ["kernel", "cli"]', 'imports = ["kernel"]'
)
TIGHTER_CLI = TIGHTER_POLICY.replace(
    'imports = ["kernel", "service"]', 'imports = ["kernel"]'
)
SERVICE_CODE = "import app.kernel\nimport app.cli\n"
CONDEMNED = "app.service -> app.cli"
NEW_IMPORT = "app.cli -> app.service"
GROWN = "baseline holds edges the base"
FLAG = "--allow-config-change"
BASE = ("--base-ref", "HEAD", "--require-base")


def _adopted(repo: LayersRepo) -> None:
    """Base: a baselined kernel violation and an allowed service -> cli import."""
    repo.write("pyproject.toml", BASE_POLICY)
    repo.edit("service", SERVICE_CODE)
    repo.adopt()
    repo.commit_as_origin_main()
    assert json.loads(repo.baseline.read_text()) == {"app.kernel": ["app.service"]}


class TestReviewedTightening:
    def test_update_writes_the_newly_condemned_rows(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        code, out = repo.run("--update", FLAG, "--source", "PL-1902")
        assert code == 0, out
        assert json.loads(repo.baseline.read_text()) == {
            "app.kernel": ["app.service"],
            "app.service": ["app.cli"],
        }

    def test_update_audits_the_adoption_with_the_rows(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        repo.run("--update", FLAG, "--source", "PL-1902")
        entry = repo.audit[-1]
        assert (entry["config_change"], entry["added"]) == (True, [CONDEMNED])

    def test_check_passes_after_the_update(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        repo.run("--update", FLAG)
        code, out = repo.run("--check", *BASE, FLAG)
        assert code == 0, out

    def test_tripwire_passes_after_the_update(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        repo.run("--update", FLAG)
        repo.commit()
        code, out = repo.run("--check", "--base-ref", "HEAD~1", "--require-base")
        assert code == 1
        assert "baseline holds edges the base" in out
        code, out = repo.run(
            "--check", "--base-ref", "HEAD~1", "--require-base", "--tripwire", FLAG
        )
        assert code == 0, out


class TestTighteningRefusals:
    def test_a_new_import_in_the_same_change_is_refused_by_update(
        self, repo: LayersRepo
    ) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_CLI)
        repo.edit("cli", "import app.service\n")
        code, out = repo.run("--update", FLAG)
        assert code == 1
        assert NEW_IMPORT in out
        assert json.loads(repo.baseline.read_text()) == {"app.kernel": ["app.service"]}

    def test_a_new_import_in_the_same_change_fails_check(
        self, repo: LayersRepo
    ) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_CLI)
        repo.edit("cli", "import app.service\n")
        repo.baseline.write_text(
            json.dumps(
                {
                    "app.kernel": ["app.service"],
                    "app.service": ["app.cli"],
                    "app.cli": ["app.service"],
                }
            )
        )
        code, out = repo.run("--check", *BASE, FLAG)
        assert code == 1
        assert GROWN in out
        assert NEW_IMPORT in out

    def test_without_the_flag_update_refuses(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        code, out = repo.run("--update")
        assert code == 1
        assert CONDEMNED in out

    def test_without_the_flag_check_reports_baseline_grown(
        self, repo: LayersRepo
    ) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        repo.baseline.write_text(
            json.dumps({"app.kernel": ["app.service"], "app.service": ["app.cli"]})
        )
        code, out = repo.run("--check", *BASE)
        assert code == 1
        assert GROWN in out
        assert CONDEMNED in out
