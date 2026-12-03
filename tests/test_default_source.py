"""A gate run without a source directory finds the project's package."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from oo_ratchet.sources import Sources


def _project(root: Path, name: str, packages: tuple[str, ...]) -> None:
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0"\n', encoding="utf-8"
    )
    for package in packages:
        pkg = root / "src" / package
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "mod.py").write_text("X = 1\n", encoding="utf-8")


def test_the_only_package_under_src_is_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "shop", ("shop",))
    monkeypatch.chdir(tmp_path)
    assert Sources.select([], None) == Path(tmp_path / "src" / "shop")


def test_the_package_named_like_the_project_wins_among_several(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "punt-shop", ("punt_shop", "helpers"))
    monkeypatch.chdir(tmp_path)
    assert Sources.select([], None) == Path(tmp_path / "src" / "punt_shop")


def test_several_packages_none_named_like_the_project_say_which_to_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "shop", ("alpha", "beta"))
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="alpha, beta"):
        Sources.select([], None)


def test_no_package_at_all_keeps_the_required_source_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "shop", ())
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="required: src"):
        Sources.select([], None)


def test_a_named_source_still_wins_over_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "shop", ("shop", "other"))
    monkeypatch.chdir(tmp_path)
    assert Sources.select(["src/other"], None) == Path("src/other")


@pytest.mark.slow
@pytest.mark.parametrize(
    "argv",
    (
        ["oo", "--threshold"],
        ["coupling", "--threshold"],
        ["suppressions", "--threshold"],
        ["design"],
        ["layers", "--json"],
        ["goal", "show"],
    ),
)
def test_every_gate_runs_from_the_project_root_without_a_source(
    tmp_path: Path, argv: list[str]
) -> None:
    _project(tmp_path, "shop", ("shop",))
    run = subprocess.run(
        [sys.executable, "-m", "oo_ratchet", *argv],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert "required: src" not in run.stderr, run.stderr


def test_a_package_linked_from_outside_the_checkout_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    (project / "src").mkdir(parents=True)
    _project(project, "shop", ())
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "__init__.py").write_text("", encoding="utf-8")
    (project / "src" / "shop").symlink_to(outside)
    monkeypatch.chdir(project)
    with pytest.raises(ValueError, match="outside the project checkout"):
        Sources.select([], None)


def test_an_unlistable_package_is_not_skipped_for_a_readable_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "shop", ("shop", "locked"))
    monkeypatch.chdir(tmp_path)
    locked = tmp_path / "src" / "locked"
    locked.chmod(0)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("permissions are not enforced for this user")
        with pytest.raises(Exception, match="locked"):
            Sources.select([], None)
    finally:
        locked.chmod(0o755)
