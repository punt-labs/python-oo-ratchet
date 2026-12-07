"""A reviewed policy tightening records the imports it newly condemns (PL-1902).

The base policy lets ``service`` import ``cli``; the base code does (an allowed
import). The change removes that permission and edits no source, so the stricter
policy condemns an import that already existed. ``--allow-config-change`` lets
the baseline take exactly such rows: imports in the base code, allowed by the
base policy, condemned by the current one. Anything else still fails.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

from oo_ratchet.core.adapters.scratchtree import GitScratchTree
from oo_ratchet.core.domain.errors import GitError

if TYPE_CHECKING:
    import pytest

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


def _adopted(repo: LayersRepo) -> str:
    """Base: a baselined kernel violation and an allowed service -> cli import."""
    repo.write("pyproject.toml", BASE_POLICY)
    repo.edit("service", SERVICE_CODE)
    repo.adopt()
    sha = repo.commit_as_origin_main()
    assert json.loads(repo.baseline.read_text()) == {"app.kernel": ["app.service"]}
    return sha


def _rows(out: str) -> list[str]:
    """Return the indented rows of a report."""
    return [line.strip() for line in out.splitlines() if line.startswith("  ")]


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
        assert _rows(out) == [NEW_IMPORT]
        assert CONDEMNED not in out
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
        assert CONDEMNED not in out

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


def _base_already_condemns(repo: LayersRepo) -> None:
    """Base: the base policy condemns service -> cli but the baseline lacks it."""
    repo.write("pyproject.toml", TIGHTER_POLICY)
    repo.edit("service", SERVICE_CODE)
    repo.adopt()
    repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
    repo.commit_as_origin_main()


class TestConditionTwo:
    """An import the base policy already condemned is not a tightening."""

    def test_update_refuses_a_row_the_base_policy_condemned(
        self, repo: LayersRepo
    ) -> None:
        _base_already_condemns(repo)
        repo.write("pyproject.toml", TIGHTER_CLI)
        code, out = repo.run("--update", FLAG)
        assert code == 1
        assert _rows(out) == [CONDEMNED]
        assert json.loads(repo.baseline.read_text()) == {"app.kernel": ["app.service"]}

    def test_check_refuses_a_row_the_base_policy_condemned(
        self, repo: LayersRepo
    ) -> None:
        _base_already_condemns(repo)
        repo.write("pyproject.toml", TIGHTER_CLI)
        repo.baseline.write_text(
            json.dumps({"app.kernel": ["app.service"], "app.service": ["app.cli"]})
        )
        code, out = repo.run("--check", *BASE, FLAG)
        assert code == 1
        assert GROWN in out
        assert CONDEMNED in out


class TestBaseCommitRecorded:
    def test_the_audit_entry_names_the_base_commit(self, repo: LayersRepo) -> None:
        sha = _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        repo.run("--update", FLAG)
        assert repo.audit[-1]["base"] == sha


class TestFailClosed:
    def test_an_unknown_base_ref_fails(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        repo.run("--update", FLAG)
        code, out = repo.run("--check", "--base-ref", "0" * 40, "--require-base", FLAG)
        assert code == 1
        assert "Traceback" not in out

    def test_a_base_without_a_layers_table_fails(self, repo: LayersRepo) -> None:
        repo.write("pyproject.toml", "[project]\nname = 'app'\n")
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        repo.commit_as_origin_main()
        repo.write("pyproject.toml", TIGHTER_POLICY)
        repo.edit("service", SERVICE_CODE)
        repo.baseline.write_text(
            json.dumps({"app.kernel": ["app.service"], "app.service": ["app.cli"]})
        )
        code, out = repo.run("--check", *BASE, FLAG)
        assert code == 1
        assert "no layer config at the base" in out

    def test_update_without_a_base_policy_accepts_nothing(
        self, repo: LayersRepo
    ) -> None:
        repo.write("pyproject.toml", "[project]\nname = 'app'\n")
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        repo.commit_as_origin_main()
        repo.write("pyproject.toml", TIGHTER_POLICY)
        repo.edit("service", SERVICE_CODE)
        code, out = repo.run("--update", FLAG)
        assert code == 1
        assert "no rows were accepted as policy tightening" in out

    def test_a_package_missing_at_the_base_accepts_nothing(
        self, repo: LayersRepo
    ) -> None:
        repo.write("pyproject.toml", BASE_POLICY)
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        for name in ("__init__", "kernel", "service", "cli"):
            (repo.root / f"src/app/{name}.py").rename(repo.root / f"{name}.bak")
        repo.commit_as_origin_main()
        for name in ("__init__", "kernel", "service", "cli"):
            (repo.root / f"{name}.bak").rename(repo.root / f"src/app/{name}.py")
        repo.edit("service", SERVICE_CODE)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        code, out = repo.run("--update", FLAG)
        assert code == 1
        assert "could not be scanned" in out
        assert "no rows were accepted as policy tightening" in out

    def test_a_base_that_does_not_parse_is_a_one_line_fail(
        self, repo: LayersRepo
    ) -> None:
        repo.write("pyproject.toml", BASE_POLICY)
        repo.edit("service", "def broken(:\n")
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        repo.commit_as_origin_main()
        repo.edit("service", SERVICE_CODE)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        code, out = repo.run("--update", FLAG)
        assert code == 1
        assert out.startswith("FAIL: base code at ")
        assert "oo-scratch" not in out
        assert len(out.strip().splitlines()) == 1

    def test_a_failed_checkout_is_a_one_line_fail(
        self, repo: LayersRepo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        monkeypatch.setattr(GitScratchTree, "open", _broken_open)
        code, out = repo.run("--update", FLAG)
        assert code == 1
        assert "cannot check out" in out
        assert len(out.strip().splitlines()) == 1


class TestScratchTree:
    def test_no_worktree_is_left_behind(self, repo: LayersRepo) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        assert repo.run("--update", FLAG)[0] == 0
        assert len(repo.worktrees()) == 1

    def test_a_failed_removal_is_in_the_report(
        self, repo: LayersRepo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _adopted(repo)
        repo.write("pyproject.toml", TIGHTER_POLICY)
        kept: list[object] = []
        real = shutil.rmtree

        def failing(path: object, *_args: object, **_kwargs: object) -> None:
            kept.append(path)
            raise OSError("busy")

        monkeypatch.setattr(shutil, "rmtree", failing)
        code, out = repo.run("--update", FLAG)
        monkeypatch.setattr(shutil, "rmtree", real)
        for path in kept:
            real(str(path))
        assert code == 0
        assert "could not be removed" in out

    def test_no_checkout_when_nothing_needs_the_exemption(
        self, repo: LayersRepo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _adopted(repo)
        monkeypatch.setattr(GitScratchTree, "open", _forbidden_open)
        assert repo.run("--check", *BASE, FLAG)[0] == 0
        assert repo.run("--update", FLAG)[0] == 0

    def test_no_checkout_when_the_policy_is_unchanged(
        self, repo: LayersRepo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _adopted(repo)
        repo.edit("kernel", "import app.service\nimport app.cli\n")
        monkeypatch.setattr(GitScratchTree, "open", _forbidden_open)
        code, out = repo.run("--update", FLAG)
        assert code == 1
        assert "app.kernel -> app.cli" in out


def _broken_open(_self: GitScratchTree, ref: str) -> NoReturn:
    raise GitError(f"cannot check out {ref} in a scratch directory")


def _forbidden_open(_self: GitScratchTree, _ref: str) -> NoReturn:
    raise AssertionError("the base was checked out")


NAMES = ("__init__", "kernel", "service", "cli")


def _stash_package(repo: LayersRepo, where: Path) -> None:
    """Move the package's files from ``src/app`` to ``where``."""
    where.mkdir(parents=True)
    for name in NAMES:
        (repo.root / f"src/app/{name}.py").rename(where / f"{name}.py")
    (repo.root / "src/app").rmdir()


def _restore_package(repo: LayersRepo, where: Path) -> None:
    """Copy the package back to ``src/app`` and tighten the policy."""
    (repo.root / "src/app").mkdir(parents=True, exist_ok=True)
    for name in NAMES:
        shutil.copy(where / f"{name}.py", repo.root / f"src/app/{name}.py")
    repo.write("pyproject.toml", TIGHTER_POLICY)


class TestPackageAtTheBase:
    def test_a_package_moved_since_the_base_is_still_compared(
        self, repo: LayersRepo
    ) -> None:
        repo.write("pyproject.toml", BASE_POLICY)
        repo.edit("service", SERVICE_CODE)
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        _stash_package(repo, repo.root / "lib/app")
        repo.commit_as_origin_main()
        _restore_package(repo, repo.root / "lib/app")
        code, out = repo.run("--update", FLAG)
        assert code == 0, out
        assert json.loads(repo.baseline.read_text()) == {
            "app.kernel": ["app.service"],
            "app.service": ["app.cli"],
        }

    def test_a_package_moved_leaving_unrelated_files_behind_is_still_compared(
        self, repo: LayersRepo
    ) -> None:
        repo.write("pyproject.toml", BASE_POLICY)
        repo.edit("service", SERVICE_CODE)
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        _stash_package(repo, repo.root / "lib/app")
        repo.write("src/app/stray.py", "X = 1\n")
        repo.commit_as_origin_main()
        (repo.root / "src/app/stray.py").unlink()
        _restore_package(repo, repo.root / "lib/app")
        code, out = repo.run("--update", FLAG)
        assert code == 0, out
        assert json.loads(repo.baseline.read_text()) == {
            "app.kernel": ["app.service"],
            "app.service": ["app.cli"],
        }

    def test_a_namespace_whose_root_moved_is_still_compared(
        self, repo: LayersRepo
    ) -> None:
        repo.write("pyproject.toml", BASE_POLICY)
        repo.edit("service", SERVICE_CODE)
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        _stash_package(repo, repo.root / "lib/app")
        (repo.root / "lib/app/__init__.py").unlink()
        repo.commit_as_origin_main()
        (repo.root / "lib/app/__init__.py").write_text("")
        _restore_package(repo, repo.root / "lib/app")
        (repo.root / "src/app/__init__.py").unlink()
        code, out = repo.run_on(
            repo.root / "src/app", "--namespace", "app", "--update", FLAG
        )
        assert code == 0, out
        assert json.loads(repo.baseline.read_text()) == {
            "app.kernel": ["app.service"],
            "app.service": ["app.cli"],
        }

    def test_a_directory_inside_another_package_is_not_the_namespace(
        self, repo: LayersRepo
    ) -> None:
        repo.write("pyproject.toml", BASE_POLICY)
        repo.edit("service", SERVICE_CODE)
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        _stash_package(repo, repo.root / "lib/parent/app")
        (repo.root / "lib/parent/app/__init__.py").unlink()
        repo.write("lib/parent/__init__.py", "")
        repo.commit_as_origin_main()
        (repo.root / "lib/parent/app/__init__.py").write_text("")
        _restore_package(repo, repo.root / "lib/parent/app")
        (repo.root / "src/app/__init__.py").unlink()
        code, out = repo.run_on(
            repo.root / "src/app", "--namespace", "app", "--update", FLAG
        )
        assert code == 1, out
        assert json.loads(repo.baseline.read_text()) == {"app.kernel": ["app.service"]}

    def test_a_namespace_whose_portions_all_moved_is_still_compared(
        self, repo: LayersRepo
    ) -> None:
        repo.write("pyproject.toml", BASE_POLICY)
        repo.edit("service", SERVICE_CODE)
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        for name, home in (("kernel", "one"), ("service", "one"), ("cli", "two")):
            repo.write(
                f"lib/{home}/app/{name}.py",
                (repo.root / f"src/app/{name}.py").read_text(),
            )
        shutil.rmtree(repo.root / "src/app")
        repo.commit_as_origin_main()
        for name, home in (("kernel", "one"), ("service", "one"), ("cli", "two")):
            repo.write(
                f"src/{home}/app/{name}.py",
                (repo.root / f"lib/{home}/app/{name}.py").read_text(),
            )
        repo.write("pyproject.toml", TIGHTER_POLICY)
        code, out = repo.run_on(
            repo.root / "src/one/app",
            str(repo.root / "src/two/app"),
            "--namespace",
            "app",
            "--update",
            FLAG,
        )
        assert code == 0, out
        assert json.loads(repo.baseline.read_text()) == {
            "app.kernel": ["app.service"],
            "app.service": ["app.cli"],
        }

    def test_a_base_package_that_reads_outside_the_checkout_is_refused(
        self, repo: LayersRepo
    ) -> None:
        outside = repo.root.parent / "outside-app"
        repo.write("pyproject.toml", BASE_POLICY)
        repo.edit("service", SERVICE_CODE)
        repo.baseline.write_text(json.dumps({"app.kernel": ["app.service"]}))
        _stash_package(repo, outside)
        (repo.root / "src/app").symlink_to(outside)
        repo.commit_as_origin_main()
        (repo.root / "src/app").unlink()
        _restore_package(repo, outside)
        code, out = repo.run("--update", FLAG)
        assert code == 1
        assert "outside" in out
        assert len(out.strip().splitlines()) == 1
        assert json.loads(repo.baseline.read_text()) == {"app.kernel": ["app.service"]}
