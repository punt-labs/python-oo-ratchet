"""A base that does not resolve is named the way the user asked for it.

``--base-ref REF`` that does not resolve names REF; origin/main played no
part, so the message neither mentions it nor advises passing ``--base-ref``.
With no ``--base-ref`` the base is the merge base of origin/main and HEAD, and
the message keeps saying so.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox
    from tests.layers_repo import LayersRepo

pytestmark = pytest.mark.slow

GATES = ("oo", "coupling", "suppressions", "layers")
STATE = Path(".punt-labs/oo-ratchet")
NAMED = "FAIL: cannot resolve --base-ref nosuchref with an in-tree baseline present"
DEFAULT = (
    "FAIL: cannot resolve merge-base (origin/main unfetched or stale) with an "
    "in-tree baseline present; fetch origin/main or pass --base-ref"
)
UPDATES = {
    "oo": (
        "FAIL: cannot resolve --base-ref nosuchref with an in-tree baseline "
        "present; run `oo reconcile` for an intentional whole-tree sweep"
    ),
    "coupling": (
        "FAIL: cannot resolve --base-ref nosuchref with a coupling baseline "
        "present; run `coupling rebaseline --reason TEXT` for an intentional "
        "whole-tree reset"
    ),
}


DEFAULT_UPDATES = {
    "oo": (
        "FAIL: cannot resolve base (origin/main unfetched or stale) with "
        "an in-tree baseline present; fetch origin/main, pass --base-ref, "
        "or run `oo reconcile` for an intentional whole-tree sweep"
    ),
    "coupling": (
        "FAIL: cannot resolve base (origin/main unfetched or stale) with a coupling "
        "baseline present; fetch origin/main, pass --base-ref, or run "
        "`coupling rebaseline --reason TEXT` for an intentional whole-tree reset"
    ),
}


def _adopt(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> None:
    """Commit the package as origin/main and write every gate's baseline."""
    repo.write("src/app/kernel.py", "")
    repo.commit_as_origin_main()
    for gate in GATES:
        assert main([gate, "update", "src/app"]) == 0, gate
    repo.commit()
    capsys.readouterr()


def _state() -> dict[str, str]:
    return {p.name: p.read_text() for p in sorted(STATE.iterdir())}


@pytest.mark.parametrize("gate", GATES)
def test_check_names_the_base_ref_that_does_not_resolve(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(repo, capsys)
    before = _state()
    assert main([gate, "check", "src/app", "--base-ref", "nosuchref"]) == 1
    out = capsys.readouterr().out
    assert out.splitlines() == [NAMED]
    assert _state() == before


@pytest.mark.parametrize("gate", GATES)
def test_check_json_names_the_base_ref_that_does_not_resolve(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(repo, capsys)
    assert main([gate, "check", "src/app", "--base-ref", "nosuchref", "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"command", "exit", "report"}
    assert payload["exit"] == 1
    assert payload["report"] == [NAMED]


@pytest.mark.parametrize("gate", sorted(UPDATES))
def test_update_names_the_base_ref_that_does_not_resolve(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(repo, capsys)
    before = _state()
    assert main([gate, "update", "src/app", "--base-ref", "nosuchref"]) == 1
    out = capsys.readouterr().out
    assert out.splitlines() == [UPDATES[gate]]
    assert _state() == before


@pytest.mark.parametrize("gate", GATES)
def test_check_without_base_ref_still_blames_origin_main(
    gate: str,
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _adopt(repo, capsys)
    git_sandbox.run_git("update-ref", "-d", "refs/remotes/origin/main")
    assert main([gate, "check", "src/app"]) == 1
    assert capsys.readouterr().out.splitlines() == [DEFAULT]


@pytest.mark.parametrize("gate", sorted(DEFAULT_UPDATES))
def test_update_without_base_ref_still_blames_origin_main(
    gate: str,
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The default-base update message is the one main printed, word for word."""
    _adopt(repo, capsys)
    git_sandbox.run_git("update-ref", "-d", "refs/remotes/origin/main")
    before = _state()
    assert main([gate, "update", "src/app"]) == 1
    assert capsys.readouterr().out.splitlines() == [DEFAULT_UPDATES[gate]]
    assert _state() == before


@pytest.mark.parametrize("gate", GATES)
def test_a_control_character_in_the_ref_is_shown_escaped_on_one_line(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A newline in --base-ref cannot split or overwrite the failure line."""
    _adopt(repo, capsys)
    assert main([gate, "check", "src/app", "--base-ref", "bad\nref\r"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL: cannot resolve --base-ref bad\\nref\\r with an in-tree baseline present"
    ]


REQUIRED = "FAIL: cannot resolve --base-ref nosuchref and --require-base is set"
REQUIRED_DEFAULT = "FAIL: base ref unresolvable and --require-base is set"
REQUIRED_VERBS = (
    *((gate, "check") for gate in GATES),
    ("oo", "update"),
    ("coupling", "update"),
)


@pytest.mark.parametrize(("gate", "verb"), REQUIRED_VERBS)
def test_require_base_names_the_base_ref_that_does_not_resolve(
    gate: str, verb: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(repo, capsys)
    before = _state()
    args = [gate, verb, "src/app", "--base-ref", "nosuchref", "--require-base"]
    assert main(args) == 1
    assert capsys.readouterr().out.splitlines() == [REQUIRED]
    assert _state() == before


@pytest.mark.parametrize(("gate", "verb"), REQUIRED_VERBS)
def test_require_base_json_names_the_base_ref_that_does_not_resolve(
    gate: str, verb: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(repo, capsys)
    args = [gate, verb, "src/app", "--base-ref", "nosuchref", "--require-base"]
    assert main([*args, "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["exit"] == 1
    assert payload["report"] == [REQUIRED]


@pytest.mark.parametrize(("gate", "verb"), REQUIRED_VERBS)
def test_require_base_without_base_ref_keeps_its_message(
    gate: str,
    verb: str,
    repo: LayersRepo,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """With no --base-ref there is no ref to name; the message stays as it was."""
    _adopt(repo, capsys)
    git_sandbox.run_git("update-ref", "-d", "refs/remotes/origin/main")
    assert main([gate, verb, "src/app", "--require-base"]) == 1
    assert capsys.readouterr().out.splitlines() == [REQUIRED_DEFAULT]


@pytest.mark.parametrize("gate", GATES)
def test_require_base_shows_a_control_character_escaped_on_one_line(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(repo, capsys)
    args = [gate, "check", "src/app", "--base-ref", "bad\nref\r", "--require-base"]
    assert main(args) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL: cannot resolve --base-ref bad\\nref\\r and --require-base is set"
    ]


def test_scoped_rebaseline_shows_a_control_character_escaped_on_one_line(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """``coupling rebaseline --file`` names a bad --base-ref on one line too."""
    _adopt(repo, capsys)
    before = _state()
    args = ["coupling", "rebaseline", "src/app", "--file", "src/app/kernel.py"]
    args += ["--reason", "x", "--base-ref", "bad\nref\r", "--require-base"]
    assert main(args) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL: cannot resolve --base-ref bad\\nref\\r"
    ]
    assert _state() == before


@pytest.mark.parametrize(
    "verb",
    [
        ["rebaseline", "src/app", "--reason", "x"],
        ["relax", "src/app", "--file", "src/app/kernel.py", "--justify", "x"],
    ],
    ids=["whole-tree-rebaseline", "relax"],
)
def test_unscoped_writes_show_a_control_character_escaped_on_one_line(
    verb: list[str], repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whole-tree ``coupling rebaseline`` and ``coupling relax`` escape it too."""
    _adopt(repo, capsys)
    before = _state()
    assert main(["coupling", *verb, "--base-ref", "bad\nref\r"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL: cannot resolve --base-ref bad\\nref\\r"
    ]
    assert _state() == before


@pytest.mark.parametrize("gate", ["oo", "coupling", "suppressions"])
def test_an_empty_ref_is_shown_quoted(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty --base-ref is named as ``''``, not as a blank."""
    _adopt(repo, capsys)
    assert main([gate, "check", "src/app", "--base-ref", "", "--require-base"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL: cannot resolve --base-ref '' and --require-base is set"
    ]


@pytest.mark.parametrize("require", [["--require-base"], []], ids=["require", "plain"])
@pytest.mark.parametrize("gate", ["oo", "coupling", "suppressions"])
def test_a_named_ref_outside_a_repository_blames_the_repository(
    gate: str,
    require: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Outside any repository a named ref cannot exist: say so, never pass."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    # The scratch root may be a repository of its own: git stops above here.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.chdir(tmp_path)
    assert main([gate, "check", "pkg", "--base-ref", "main", *require]) == 1
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1, out
    assert out[0].startswith("FAIL: --base-ref main needs a git repository; "), out
    assert out[0].endswith("is not inside one"), out
    assert not (tmp_path / STATE).exists()


def _outside(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> Path:
    """Return a project directory ``name`` that no git repository holds."""
    project = tmp_path / name
    (project / "pkg").mkdir(parents=True)
    (project / "pkg" / "__init__.py").write_text("")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.chdir(project)
    return project


@pytest.mark.parametrize("gate", ["oo", "coupling", "suppressions"])
def test_advise_mode_outside_a_repository_blames_the_repository(
    gate: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """``mode = "advise"`` does not turn the missing repository into a crash."""
    project = _outside(tmp_path, monkeypatch, "proj")
    (project / "pyproject.toml").write_text(
        f'[tool.oo-ratchet.{gate}]\nmode = "advise"\n'
    )
    assert main([gate, "check", "pkg", "--base-ref", "main"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1, out
    assert out[0].startswith("FAIL: --base-ref main needs a git repository; "), out


def test_a_control_character_in_the_directory_stays_on_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The directory named in the no-repository failure is escaped like the ref."""
    _outside(tmp_path, monkeypatch, "bad\ndir")
    assert main(["oo", "check", "pkg", "--base-ref", "main"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1, out
    assert "bad\\ndir" in out[0], out
