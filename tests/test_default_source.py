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
        ["oo", "show", "--per-file"],
        ["coupling", "show", "--per-file"],
        ["suppressions", "show", "--per-file"],
        ["design", "list"],
        ["layers", "show", "--json"],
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
    assert "oo-ratchet: error:" not in run.stderr, run.stderr  # no usage error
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


def _module(root: Path, relative: str) -> None:
    path = root / "src" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("X = 1\n", encoding="utf-8")


def test_a_helper_never_stands_in_for_the_projects_namespace_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "punt-shop", ("helpers",))
    _module(tmp_path, "punt_shop/core.py")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="punt_shop"):
        Sources.select([], None)


def test_a_sole_package_beside_other_code_is_not_guessed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "shop", ("helpers",))
    _module(tmp_path, "loose.py")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="pass one as src"):
        Sources.select([], None)


@pytest.mark.parametrize("setting", ('namespace = "punt_x"', "roots = []"))
def test_a_configured_selection_is_never_replaced_by_a_guess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str
) -> None:
    _project(tmp_path, "shop", ("helpers",))
    with (tmp_path / "pyproject.toml").open("a", encoding="utf-8") as file:
        file.write(f"[tool.oo-ratchet]\n{setting}\n")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="required: src"):
        Sources.select([], None)


def test_a_hidden_directory_is_not_a_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "shop", (".hidden",))
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="required: src"):
        Sources.select([], None)


def test_a_nested_checkout_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, "shop", ("vendored",))
    (tmp_path / "src" / "vendored" / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="its own checkout"):
        Sources.select([], None)


def test_glob_characters_in_the_projects_path_are_literal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "p[1]"
    project.mkdir()
    _project(project, "shop", ("shop",))
    (tmp_path / "p1" / "src" / "other").mkdir(parents=True)
    (tmp_path / "p1" / "src" / "other" / "__init__.py").write_text("")
    monkeypatch.chdir(project)
    assert Sources.select([], None) == project / "src" / "shop"


@pytest.mark.parametrize(
    ("text", "message"),
    (
        ('project = "oops"\n', r"pyproject\.toml: \[project\] must be a table"),
        ("[project]\nname = 3\n", r"pyproject\.toml: \[project\] name"),
        ("[project\n", r"pyproject\.toml: "),
    ),
)
def test_a_broken_pyproject_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str, message: str
) -> None:
    _project(tmp_path, "shop", ("a", "b"))
    (tmp_path / "pyproject.toml").write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match=message):
        Sources.select([], None)


def test_the_discovered_source_is_announced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _project(tmp_path, "shop", ("shop",))
    monkeypatch.chdir(tmp_path)
    Sources.select([], None)
    assert f"no source named; scanning {tmp_path / 'src' / 'shop'}" in caplog.text


def test_a_literal_star_directory_does_not_hide_the_wildcard_matches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for branch in ("*", "alpha"):
        _module(tmp_path, f"../packages/{branch}/src/app/{len(branch)}m.py")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.oo-ratchet]\nnamespace = "app"\nroots = ["packages/*/src/app"]\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    selected = Sources.select([], None)
    assert isinstance(selected, Sources)
    assert len(selected.roots) == 2


def test_configured_roots_under_a_bracketed_project_stay_in_that_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("p[1]", "p1"):
        _module(tmp_path / name, "app/m.py")
    project = tmp_path / "p[1]"
    (project / "pyproject.toml").write_text(
        '[tool.oo-ratchet]\nnamespace = "app"\nroots = ["src/app"]\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(project)
    selected = Sources.select([], None)
    assert isinstance(selected, Sources)
    assert selected.roots == ((project / "src" / "app").resolve(),)


@pytest.mark.parametrize(
    ("project", "package"),
    (("my.pkg", "my_pkg"), ("My-Shop", "my_shop"), ("shop", "Shop")),
)
def test_the_project_name_matches_its_package_however_it_is_spelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, project: str, package: str
) -> None:
    _project(tmp_path, project, (package, "helpers"))
    monkeypatch.chdir(tmp_path)
    assert Sources.select([], None) == tmp_path / "src" / package
