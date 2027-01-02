"""``goal show --base-ref REF``: warn when the goal tables loosened since the base."""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from tests.goal.test_goal_show import GoalRunner
from tests.layers_repo import PYPROJECT, LayersRepo
from tests.programs import program

pytestmark = pytest.mark.slow

WARNING = "WARNING: target changed since "
SUPPRESSIONS = '\n[tool.oo-ratchet.goal.suppressions]\nmode = "advise"\nallow = 0\n'


def table(
    allow: int, mode: str = "advise", cap: int | None = None, extra: str = ""
) -> str:
    """Return the goal tables of the sandbox repository."""
    head = "[tool.oo-ratchet.goal]\n"
    if cap is not None:
        head += f"trade-cap = {cap}\n"
    layers = f'[tool.oo-ratchet.goal.layers]\nmode = "{mode}"\nallow = {allow}\n'
    return f"{head}\n{layers}{extra}"


IGNORES = '\n[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["S101", "D"]\n'


def accepting(*rules: str) -> str:
    """Return the ruff ignores and a suppressions target accepting ``rules``."""
    listed = ", ".join(f'"{r}"' for r in rules)
    head = "\n[tool.oo-ratchet.goal.suppressions.accept]\n"
    return f'{IGNORES}{SUPPRESSIONS}{head}"tests/*" = [{listed}]\n'


def design(*rules: str) -> str:
    """Return a ``design`` target that counts exactly ``rules``."""
    listed = ", ".join(f'"{r}"' for r in rules)
    head = '\n[tool.oo-ratchet.goal.design]\nmode = "advise"\nallow = 0\n'
    return f"{head}rules = [{listed}]\n"


def git(repo: LayersRepo, *args: str) -> str:
    """Run git in the sandbox repository and return its stdout."""
    done = subprocess.run(
        [program("git"), *args],
        cwd=repo.root,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


@pytest.fixture
def goal(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> GoalRunner:
    """Return a runner over the sandbox repo."""
    return GoalRunner(repo, capsys)


def committed(goal: GoalRunner, repo: LayersRepo, text: str) -> str:
    """Commit the repository with ``text`` as its goal tables; return the commit."""
    goal.target(text)
    return repo.commit()


def test_goalpost_guard_warns_when_allow_rises(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    base = committed(goal, repo, table(0))
    committed(goal, repo, table(1))
    plain, _, _ = goal.show()
    code, out, err = goal.show("--base-ref", base)
    assert (plain, err) == (code, "")
    assert f"{WARNING}{base[:10]}: allow rose: layers 0 -> 1" in out
    _, js, _ = goal.show("--base-ref", base, "--json")
    assert json.loads(js)["target_changed"] is True


def test_goalpost_guard_warns_when_accept_gains_a_pair(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    base = committed(goal, repo, table(0, extra=accepting("S101")))
    committed(goal, repo, table(0, extra=accepting("S101", "D")))
    _, out, err = goal.show("--base-ref", base)
    assert err == ""
    assert f"{WARNING}{base[:10]}: accepts widened: suppressions (tests/* D)" in out


def test_goalpost_guard_says_nothing_when_accept_shrinks(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    base = committed(goal, repo, table(0, extra=accepting("S101", "D")))
    committed(goal, repo, table(0, extra=accepting("S101")))
    _, out, _ = goal.show("--base-ref", base)
    assert WARNING not in out


LOOSENING = [
    pytest.param(
        table(0, extra=SUPPRESSIONS),
        table(0),
        "target removed: suppressions",
        id="removed",
    ),
    pytest.param(
        table(0, "enforce"),
        table(0, "advise"),
        "enforce became advise: layers",
        id="mode",
    ),
    pytest.param(table(0, cap=2), table(0, cap=3), "trade-cap rose: 2 -> 3", id="cap"),
    pytest.param(table(2), table(3), "allow rose: layers 2 -> 3", id="allow"),
    pytest.param(
        table(0, extra=design("size-cap", "thick-entry")),
        table(0, extra=design("size-cap")),
        "rules narrowed: design (thick-entry)",
        id="rules-narrowed",
    ),
]


@pytest.mark.parametrize(("before", "after", "said"), LOOSENING)
def test_fail_on_loosened_fails_each_loosening_kind(
    goal: GoalRunner, repo: LayersRepo, before: str, after: str, said: str
) -> None:
    base = committed(goal, repo, before)
    committed(goal, repo, after)
    warned, _, _ = goal.show("--base-ref", base)
    code, out, err = goal.show("--base-ref", base, "--fail-on-loosened")
    assert (warned, code, err) == (0, 1, "")
    assert f"{WARNING}{base[:10]}: {said}" in out
    assert f"FAILED: the goal loosened since {base[:10]} (--fail-on-loosened)" in out


def test_fail_on_loosened_fails_under_json(goal: GoalRunner, repo: LayersRepo) -> None:
    base = committed(goal, repo, table(2))
    committed(goal, repo, table(3))
    code, js, _ = goal.show("--base-ref", base, "--fail-on-loosened", "--json")
    assert (code, json.loads(js)["target_changed"]) == (1, True)


def test_fail_on_loosened_passes_a_tightened_goal(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    base = committed(goal, repo, table(3))
    committed(goal, repo, table(2))
    code, out, _ = goal.show("--base-ref", base, "--fail-on-loosened")
    assert (code, "FAILED" in out) == (0, False)


def test_fail_on_loosened_without_a_base_is_refused(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    committed(goal, repo, table(3))
    code, _, err = goal.show("--fail-on-loosened")
    assert (code, "--fail-on-loosened needs --base-ref" in err) == (2, True)


@pytest.mark.parametrize(("before", "after", "said"), LOOSENING)
def test_each_loosening_kind_warns(
    goal: GoalRunner, repo: LayersRepo, before: str, after: str, said: str
) -> None:
    base = committed(goal, repo, before)
    committed(goal, repo, after)
    _, out, _ = goal.show("--base-ref", base)
    assert f"{WARNING}{base[:10]}: {said}" in out
    document = json.loads(goal.show("--base-ref", base, "--json")[1])
    assert document["target_changed"] is True
    kind, detail = said.split(": ", 1)
    assert document["target_changes"] == [{"kind": kind, "detail": detail}]


TIGHTENING = [
    pytest.param(table(3), table(2), id="allow-fell"),
    pytest.param(table(0), table(0, extra=SUPPRESSIONS), id="target-added"),
    pytest.param(table(0, "advise"), table(0, "enforce"), id="advise-to-enforce"),
    pytest.param(table(0, cap=4), table(0, cap=3), id="cap-fell"),
    pytest.param(
        table(0, extra=design("size-cap")),
        table(0, extra=design("size-cap", "thick-entry")),
        id="rules-widened",
    ),
]


@pytest.mark.parametrize(("before", "after"), TIGHTENING)
def test_tightening_prints_nothing(
    goal: GoalRunner, repo: LayersRepo, before: str, after: str
) -> None:
    base = committed(goal, repo, before)
    committed(goal, repo, after)
    _, with_ref, _ = goal.show("--base-ref", base)
    _, without, _ = goal.show()
    assert with_ref == without
    document = json.loads(goal.show("--base-ref", base, "--json")[1])
    assert document["target_changed"] is False
    assert "target_changes" not in document


def test_unchanged_tables_print_nothing_even_when_head_moved(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    committed(goal, repo, table(0))
    repo.edit("service", "import app.kernel\n# moved\n")
    committed(goal, repo, table(0))
    repo.edit("service", "import app.kernel\n# moved again\n")
    head = repo.commit()
    _, out, _ = goal.show("--base-ref", head)
    assert WARNING not in out


def test_an_uncommitted_edit_is_compared_with_the_base(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    base = committed(goal, repo, table(0))
    goal.target(table(4))
    _, out, _ = goal.show("--base-ref", base)
    assert f"{WARNING}{base[:10]}: allow rose: layers 0 -> 4" in out


def test_the_merge_base_is_used_not_the_ref_tip(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    base = committed(goal, repo, table(1))
    git(repo, "checkout", "-q", "-b", "side")
    committed(goal, repo, table(0))
    git(repo, "checkout", "-q", "-")
    repo.edit("service", "import app.kernel\n# main moved on\n")
    repo.commit()
    _, out, _ = goal.show("--base-ref", "side")
    assert WARNING not in out
    assert base


def test_the_guard_never_changes_the_exit_code(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    base = committed(goal, repo, table(0, "enforce"))
    committed(goal, repo, table(0, "advise"))
    code_plain = goal.show()[0]
    code, out, _ = goal.show("--base-ref", base)
    assert code == code_plain == 0
    assert "enforce became advise" in out
    base = committed(goal, repo, table(0, "advise", cap=7))
    committed(goal, repo, table(0, "enforce", cap=7))
    assert goal.show()[0] == goal.show("--base-ref", base)[0] == 1


def test_json_without_the_flag_says_not_changed(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    committed(goal, repo, table(1))
    document = json.loads(goal.show("--json")[1])
    assert document["target_changed"] is False
    assert "target_changes" not in document


def test_unresolvable_ref_exits_2_naming_it(goal: GoalRunner, repo: LayersRepo) -> None:
    committed(goal, repo, table(0))
    code, out, err = goal.show("--base-ref", "deadbeef")
    assert code == 2
    assert "deadbeef does not name a commit" in err
    assert out == ""
    code, out, _ = goal.show("--base-ref", "deadbeef", "--json")
    assert code == 2
    assert "deadbeef" in json.loads(out)["error"]


def test_a_ref_starting_with_a_dash_is_not_a_git_option(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    committed(goal, repo, table(0))
    code, _, err = goal.show("--base-ref=--all")
    assert code == 2
    assert "--all is not a commit" in err


def test_a_base_without_a_goal_table_has_no_target_to_loosen(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    repo.write("pyproject.toml", PYPROJECT)
    base = repo.commit()
    committed(goal, repo, table(5, "advise", cap=50))
    code, out, _ = goal.show("--base-ref", base)
    assert code == 0
    assert WARNING not in out


def test_a_base_without_any_pyproject_has_no_target_to_loosen(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    (repo.root / "pyproject.toml").unlink()
    base = repo.commit()
    committed(goal, repo, table(5))
    code, out, _ = goal.show("--base-ref", base)
    assert code == 0
    assert WARNING not in out


def test_a_malformed_goal_table_at_the_base_exits_2(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    base = committed(goal, repo, "[tool.oo-ratchet.goal.layers]\nallow = -1\n")
    committed(goal, repo, table(0))
    code, _, err = goal.show("--base-ref", base)
    assert code == 2
    assert "allow must be an integer" in err


def test_a_detached_head_compares_the_same(goal: GoalRunner, repo: LayersRepo) -> None:
    base = committed(goal, repo, table(0))
    committed(goal, repo, table(2))
    git(repo, "checkout", "-q", "--detach")
    _, out, _ = goal.show("--base-ref", base)
    assert "allow rose: layers 0 -> 2" in out


def test_a_shallow_clone_without_a_merge_base_exits_2(
    goal: GoalRunner, repo: LayersRepo, tmp_path_factory: pytest.TempPathFactory
) -> None:
    committed(goal, repo, table(0))
    git(repo, "checkout", "-q", "-b", "other")
    committed(goal, repo, table(1))
    git(repo, "checkout", "-q", "-")
    committed(goal, repo, table(2))
    clone = tmp_path_factory.mktemp("clone") / "shallow"
    url = f"file://{repo.root}"
    for args in (
        ["clone", "-q", "--depth", "1", url, str(clone)],
        ["-C", str(clone), "fetch", "-q", "--depth", "1", "origin", "other"],
    ):
        subprocess.run([program("git"), *args], check=True, capture_output=True)
    src = clone / "src" / "app"
    code, _, err = goal.show("--base-ref", "FETCH_HEAD", src=src)
    assert code == 2
    assert "no merge base" in err


def test_goal_tables_under_a_nested_pyproject(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("__init__", "kernel", "service", "cli"):
        repo.write(f"proj/src/app/{name}.py", "")
    shutil.rmtree(repo.root / "src")
    nested = PYPROJECT + "\n" + table(0)
    repo.write("proj/pyproject.toml", nested)
    repo.write("pyproject.toml", "[project]\nname = 'root'\n")
    base = repo.commit()
    repo.write("proj/pyproject.toml", PYPROJECT + "\n" + table(3))
    repo.commit()
    runner = GoalRunner(repo, capsys)
    _, out, _ = runner.show("--base-ref", base, src=repo.root / "proj" / "src" / "app")
    assert f"{WARNING}{base[:10]}: allow rose: layers 0 -> 3" in out


def test_no_scratch_checkout_is_left_behind(goal: GoalRunner, repo: LayersRepo) -> None:
    base = committed(goal, repo, table(0))
    committed(goal, repo, table(1))
    goal.show("--base-ref", base)
    assert "oo-scratch" not in git(repo, "worktree", "list")


def test_adding_a_layers_target_is_not_a_narrowing_of_design_rules(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    """The layers target takes the layer rules from design: they are still counted."""
    plain = '[tool.oo-ratchet.goal.design]\nmode = "advise"\nallow = 0\n'
    base = committed(goal, repo, plain)
    committed(goal, repo, table(0, extra="\n" + plain))
    _, out, _ = goal.show("--base-ref", base)
    assert WARNING not in out


@pytest.mark.parametrize(
    ("mode", "allow", "warned"),
    [
        pytest.param("enforce", 0, False, id="as-strict"),
        pytest.param("advise", 0, True, id="advisory"),
        pytest.param("enforce", 5, True, id="higher-allowance"),
    ],
)
def test_a_new_layers_target_only_takes_over_rules_when_it_is_as_strict(
    goal: GoalRunner, repo: LayersRepo, mode: str, allow: int, *, warned: bool
) -> None:
    """Moving the layer rules to a weaker ``layers`` target loosens the goal."""
    strict = '[tool.oo-ratchet.goal.design]\nmode = "enforce"\nallow = 0\n'
    base = committed(goal, repo, strict)
    committed(goal, repo, table(allow, mode, extra="\n" + strict))
    _, out, _ = goal.show("--base-ref", base)
    assert (f"{WARNING}{base[:10]}: rules narrowed: design (" in out) is warned


def test_a_namespace_portion_added_since_the_base_does_not_block_the_comparison(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    def pyproject(allow: int) -> str:
        return (
            "[project]\nname = 'ws'\nversion = '0'\n\n"
            f'[tool.oo-ratchet.goal.suppressions]\nmode = "advise"\nallow = {allow}\n'
        )

    repo.write("pyproject.toml", pyproject(0))
    repo.write("packages/core/src/shop/a.py", "")
    base = repo.commit()
    repo.write("packages/extra/src/shop/b.py", "")  # a portion the base never had
    repo.commit()
    core = repo.root / "packages" / "core" / "src" / "shop"
    extra = repo.root / "packages" / "extra" / "src" / "shop"
    runner = GoalRunner(repo, capsys)
    both = (str(extra), "--namespace", "shop", "--base-ref", base)
    code, out, err = runner.show(*both, src=core)
    assert (code, err) == (0, "")
    assert WARNING not in out
    repo.write("pyproject.toml", pyproject(2))
    repo.commit()
    _, out, _ = runner.show(*both, src=core)
    assert f"{WARNING}{base[:10]}: allow rose: suppressions 0 -> 2" in out


def test_goalpost_guard_follows_a_renamed_project_folder(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    repo.write("old/pyproject.toml", f"{PYPROJECT}\n{table(0)}")
    repo.write("old/src/app/__init__.py", "")
    repo.write("old/src/app/kernel.py", "")
    base = repo.commit()
    git(repo, "mv", "old", "new")
    repo.write("new/pyproject.toml", f"{PYPROJECT}\n{table(1)}")
    code, out, _ = goal.show("--base-ref", base, src=repo.root / "new/src/app")
    assert code == 0
    assert WARNING in out
    assert "allow rose: layers 0 -> 1" in out


def project(repo: LayersRepo, folder: str, allow: int) -> None:
    """Write a project with its own goal under ``folder``."""
    repo.write(f"{folder}/pyproject.toml", f"{PYPROJECT}\n{table(allow)}")
    repo.write(f"{folder}/src/app/__init__.py", "")
    repo.write(f"{folder}/src/app/kernel.py", "")


def loosened_since(goal: GoalRunner, repo: LayersRepo, base: str, folder: str) -> str:
    """Return ``goal show --base-ref`` output for the project in ``folder``."""
    code, out, _ = goal.show("--base-ref", base, src=repo.root / folder / "src/app")
    assert code == 0
    return out


def test_goalpost_guard_follows_a_rename_into_a_folder_with_other_files(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    project(repo, "old", 0)
    repo.write("new/src/app/stub.py", "x = 1\n")
    repo.write("tools/helper.py", "y = 2\n")
    base = repo.commit()
    git(repo, "rm", "-q", "-r", "new")
    git(repo, "mv", "old", "new")
    git(repo, "mv", "tools/helper.py", "new/src/app/helper.py")
    repo.write("new/pyproject.toml", f"{PYPROJECT}\n{table(1)}")
    out = loosened_since(goal, repo, base, "new")
    assert "allow rose: layers 0 -> 1" in out


def test_goalpost_guard_keeps_the_root_goal_when_only_a_file_moved_in(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    goal.target(table(0))
    project(repo, "lib", 9)
    repo.write("lib/src/app/helper.py", "y = 2\n")
    base = repo.commit()
    project(repo, "new", 5)
    git(repo, "mv", "lib/src/app/helper.py", "new/src/app/helper.py")
    git(repo, "add", "new")
    out = loosened_since(goal, repo, base, "new")
    assert "allow rose: layers 0 -> 5" in out


def test_goalpost_guard_keeps_the_goal_that_governed_the_source_at_the_base(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    project(repo, "a", 0)
    project(repo, "b", 5)
    (repo.root / "pyproject.toml").unlink()
    base = repo.commit()
    git(repo, "mv", "b/pyproject.toml", "pyproject.toml")
    git(repo, "rm", "-q", "a/pyproject.toml")
    out = loosened_since(goal, repo, base, "a")
    assert "allow rose: layers 0 -> 5" in out


def test_goalpost_guard_ignores_an_unrelated_file_git_cannot_name_in_utf8(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    base = committed(goal, repo, table(0))
    (repo.root / os.fsdecode(b"caf\xe9.txt")).write_text("x\n")
    git(repo, "add", "-A")
    committed_out = goal.show("--base-ref", base)
    assert committed_out[0] == 0, committed_out[2]


def test_goalpost_guard_keeps_the_root_goal_when_git_pairs_an_unrelated_project(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    goal.target(table(0))
    repo.write("core/src/app/__init__.py", "")
    repo.write("core/src/app/kernel.py", "")
    project(repo, "legacy", 9)
    base = repo.commit()
    git(repo, "rm", "-q", "-r", "legacy")
    repo.write("core/pyproject.toml", f"{PYPROJECT}\n{table(5)}")
    git(repo, "add", "-A")
    out = loosened_since(goal, repo, base, "core")
    assert "allow rose: layers 0 -> 5" in out
