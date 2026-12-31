"""``goal show --base-ref REF``: warn when the goal tables loosened since the base."""

from __future__ import annotations

import json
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


def nested(repo: LayersRepo, name: str, goal: str) -> None:
    """Write a project folder ``name`` with its own ``goal`` tables."""
    for module in ("__init__", "kernel", "service", "cli"):
        repo.write(f"{name}/src/app/{module}.py", f'"""The {module} module."""\n')
    repo.write(f"{name}/pyproject.toml", f"{PYPROJECT}\n{goal}")


REWRITTEN = "".join(f"# line {n} of a rewritten head\n" for n in range(200))


CHECKS = ("layers", "suppressions")


def moved_goal(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str], base: str, src: str
) -> tuple[int, bool]:
    """Commit, then return the strict exit code and whether 0 -> 3 was reported."""
    repo.commit()
    code, out, _ = GoalRunner(repo, capsys).show(
        "--base-ref", base, "--fail-on-loosened", src=repo.root / src
    )
    said = (f"{WARNING}{base[:10]}: allow rose: {check} 0 -> 3" for check in CHECKS)
    return code, any(line in out for line in said)


@pytest.fixture
def monorepo(repo: LayersRepo) -> LayersRepo:
    """Return a repository of two projects, whose root declares no goal."""
    shutil.rmtree(repo.root / "src")
    repo.write("pyproject.toml", "[project]\nname = 'root'\n")
    nested(repo, "proj", table(0))
    nested(repo, "lib", table(0))
    repo.write("lib/src/app/extra.py", '"""A module that will move."""\n')
    repo.write("scripts/run.py", '"""A script outside every project."""\n')
    return repo


class TestAMovedProject:
    """A project that is not where it was is compared with the goal it had."""

    @pytest.mark.parametrize("head", ["", REWRITTEN], ids=["paired", "rewritten"])
    @pytest.mark.parametrize("package", ["app", "app2"])
    @pytest.mark.parametrize("folder", ["moved", "libs/core/moved"])
    def test_a_renamed_folder_keeps_its_old_goal(
        self,
        monorepo: LayersRepo,
        capsys: pytest.CaptureFixture[str],
        head: str,
        package: str,
        folder: str,
    ) -> None:
        base = monorepo.commit()
        (monorepo.root / folder).parent.mkdir(parents=True, exist_ok=True)
        git(monorepo, "mv", "proj", folder)
        if package != "app":
            git(monorepo, "mv", f"{folder}/src/app", f"{folder}/src/{package}")
        text = f"{head}{PYPROJECT}\n{table(3)}"
        monorepo.write(f"{folder}/pyproject.toml", text)
        src = f"{folder}/src/{package}"
        assert moved_goal(monorepo, capsys, base, src) == (1, True)

    def test_a_file_from_another_project_does_not_hide_the_old_goal(
        self, monorepo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base = monorepo.commit()
        git(monorepo, "mv", "proj", "moved")
        git(monorepo, "mv", "lib/src/app/extra.py", "moved/src/app/extra.py")
        text = f"{REWRITTEN}{PYPROJECT}\n{table(3)}"
        monorepo.write("moved/pyproject.toml", text)
        assert moved_goal(monorepo, capsys, base, "moved/src/app") == (1, True)

    def test_an_unrelated_config_moved_over_the_source_does_not_replace_its_goal(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo.write("pyproject.toml", f"{PYPROJECT}\n{table(0)}")
        repo.write("old/pyproject.toml", f"{PYPROJECT}\n{table(3)}")
        base = repo.commit()
        git(repo, "mv", "old/pyproject.toml", "src/pyproject.toml")
        assert moved_goal(repo, capsys, base, "src/app") == (1, True)

    @pytest.mark.parametrize(
        ("root", "inner", "now", "said"),
        [
            pytest.param(0, 3, 3, (1, True), id="raised-root"),
            pytest.param(3, 0, 3, (0, False), id="untouched-root"),
        ],
    )
    @pytest.mark.parametrize("source", ["src/app2", "src/tool"])
    def test_a_config_that_stayed_is_compared_with_itself(
        self,
        repo: LayersRepo,
        capsys: pytest.CaptureFixture[str],
        root: int,
        inner: int,
        now: int,
        said: tuple[int, bool],
        source: str,
    ) -> None:
        """A nested project folded into the root does not lend the root its goal."""
        nested(repo, "tools", table(inner))
        repo.write("pyproject.toml", f"{PYPROJECT}\n{table(root)}")
        base = repo.commit()
        git(repo, "mv", "src/app", "src/app2")
        git(repo, "mv", "tools/src/app", "src/tool")
        git(repo, "rm", "-q", "tools/pyproject.toml")
        repo.write("pyproject.toml", f"{PYPROJECT}\n{table(now)}")
        assert moved_goal(repo, capsys, base, source) == said

    def test_one_file_of_a_deleted_project_does_not_outvote_the_rest(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The root still declares its goal, and most files came from it."""
        shutil.rmtree(repo.root / "src")
        nested(repo, ".", table(0))
        repo.write("old/pyproject.toml", f"{PYPROJECT}\n{table(3)}")
        repo.write("old/src/app/extra.py", '"""A module that will move."""\n')
        base = repo.commit()
        (repo.root / "libs").mkdir()
        git(repo, "mv", "src", "libs/src")
        git(repo, "mv", "old/src/app/extra.py", "libs/src/app/extra.py")
        git(repo, "rm", "-q", "old/pyproject.toml")
        repo.write("libs/pyproject.toml", f"{PYPROJECT}\n{table(3)}")
        assert moved_goal(repo, capsys, base, "libs/src/app") == (1, True)

    def test_an_unrelated_broken_config_does_not_stop_the_comparison(
        self, monorepo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monorepo.write("fixtures/bad/pyproject.toml", "[broken\n")
        base = monorepo.commit()
        git(monorepo, "mv", "proj", "moved")
        monorepo.write("moved/pyproject.toml", f"{PYPROJECT}\n{table(3)}")
        monorepo.write("fixtures/bad/pyproject.toml", "[broken again\n")
        assert moved_goal(monorepo, capsys, base, "moved/src/app") == (1, True)

    @pytest.mark.parametrize("other", ["a_lib", "z_lib"])
    def test_a_tie_goes_to_the_project_that_moved(
        self, monorepo: LayersRepo, capsys: pytest.CaptureFixture[str], other: str
    ) -> None:
        nested(monorepo, other, table(0))
        for name in ("one", "two", "three", "four"):
            monorepo.write(f"{other}/src/app/{name}.py", f'"""Module {name}."""\n')
        base = monorepo.commit()
        git(monorepo, "mv", "proj", "moved")
        for name in ("one", "two", "three", "four"):
            git(monorepo, "mv", f"{other}/src/app/{name}.py", "moved/src/app")
        text = f"{REWRITTEN}{PYPROJECT}\n{table(3)}"
        monorepo.write("moved/pyproject.toml", text)
        assert moved_goal(monorepo, capsys, base, "moved/src/app") == (1, True)

    def test_a_namespace_project_moved_into_an_existing_folder_keeps_its_goal(
        self, monorepo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        head = (
            "[project]\nname = 'ws'\nversion = '0'\n\n"
            '[tool.oo-ratchet]\nnamespace = "app"\nroots = ["src/app"]\n'
        )
        monorepo.write("proj/pyproject.toml", f"{head}{SUPPRESSIONS}")
        monorepo.write("libs/README.md", "Libraries.\n")
        base = monorepo.commit()
        git(monorepo, "mv", "proj/src", "proj/pyproject.toml", "libs")
        raised = SUPPRESSIONS.replace("allow = 0", "allow = 3")
        monorepo.write("libs/pyproject.toml", f"{head}{raised}")
        assert moved_goal(monorepo, capsys, base, "libs") == (1, True)

    def test_a_folder_without_code_at_the_base_is_not_the_old_source(
        self, monorepo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monorepo.write("moved/src/app/README.md", "Nothing here yet.\n")
        base = monorepo.commit()
        git(monorepo, "rm", "-q", "moved/src/app/README.md")
        git(monorepo, "mv", "proj", "moved")
        monorepo.write("moved/pyproject.toml", f"{PYPROJECT}\n{table(3)}")
        assert moved_goal(monorepo, capsys, base, "moved/src/app") == (1, True)

    def test_an_old_config_left_behind_without_its_goal_still_counts(
        self, monorepo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base = monorepo.commit()
        (monorepo.root / "moved").mkdir()
        git(monorepo, "mv", "proj/src", "moved/src")
        monorepo.write("proj/pyproject.toml", PYPROJECT)
        monorepo.write("moved/pyproject.toml", f"{PYPROJECT}\n{table(3)}")
        assert moved_goal(monorepo, capsys, base, "moved/src/app") == (1, True)

    @pytest.mark.parametrize("taken", ["lib/src/app/extra.py", "scripts/run.py"])
    def test_a_new_project_that_takes_a_file_has_no_target_to_loosen(
        self, monorepo: LayersRepo, capsys: pytest.CaptureFixture[str], taken: str
    ) -> None:
        base = monorepo.commit()
        nested(monorepo, "added", table(3))
        git(monorepo, "mv", taken, f"added/{taken.partition('/')[2]}")
        assert moved_goal(monorepo, capsys, base, "added/src/app") == (0, False)

    def test_a_new_project_has_no_target_to_loosen(
        self, monorepo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base = monorepo.commit()
        nested(monorepo, "added", table(3))
        assert moved_goal(monorepo, capsys, base, "added/src/app") == (0, False)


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
