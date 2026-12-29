"""A finding follows its module through a git rename."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.domain.errors import GitError
from tests.design.test_design_enforce import SHOP, STOCK, run
from tests.design.test_design_shadow import git, scan, seed, write
from tests.design.test_design_shadow import repo as repo

GREETER = (
    "class Greeter:\n    def greet(self, name: str) -> str:\n"
    "        return 'hi ' + name\n"
)
USE = "from pkg.{module} import Greeter\nITEMS = [Greeter()]\n"
KEY = {"rule": "stateless-single-method", "symbol": "Greeter"}


def move(repo: Path, old: str, new: str) -> None:
    (repo / "pkg" / new).parent.mkdir(parents=True, exist_ok=True)
    git(repo, "mv", f"pkg/{old}", f"pkg/{new}")


def renamed(repo: Path) -> None:
    seed(repo, {"core.py": GREETER, "use.py": USE.format(module="core")})
    move(repo, "core.py", "kernel.py")
    write(repo, {"use.py": USE.format(module="kernel")})


def test_renaming_a_module_adds_no_finding(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    renamed(repo)
    assert run(repo, "check") == 0
    assert not capsys.readouterr().err


def test_diff_lists_a_renamed_finding_as_neither_added_nor_removed(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    renamed(repo)
    report = json.loads(scan(repo, capsys, "--json"))
    for tier in ("tier0", "tier1"):
        assert report[tier] == {"added": [], "removed": []}
    assert report["verdict"] == "neutral"
    text = scan(repo, capsys)
    assert "tier1 added (0):\ntier1 removed (0):" in text


def rings(repo: Path) -> None:
    table = '[tool.oo-ratchet.layers]\ndomain=["pkg.domain*"]\n'
    table += 'adapters=["pkg.adapters*"]\n'
    (repo / "pyproject.toml").write_text(table)
    git(repo, "add", "pyproject.toml")


def test_one_finding_more_than_the_rename_carried_is_refused(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rings(repo)
    line = "from pkg.adapters.disk import Disk\n"
    disk = "class Disk:\n    pass\n"
    seed(repo, {"domain/core.py": line * 2, "adapters/disk.py": disk})
    move(repo, "domain/core.py", "domain/kernel.py")
    write(repo, {"domain/kernel.py": line * 3})
    assert run(repo, "check") == 1
    err = capsys.readouterr().err
    assert "1 added gate-capable finding(s)" in err
    assert "(layer-import, pkg.domain.kernel, Disk)" in err


def test_a_finding_the_renamed_module_gained_is_refused(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {"core.py": GREETER})
    move(repo, "core.py", "kernel.py")
    write(repo, {"kernel.py": GREETER + GREETER.replace("Greeter", "Parter")})
    assert run(repo, "check") == 1
    err = capsys.readouterr().err
    assert "pkg.kernel, Parter" in err
    assert "Greeter" not in err


def test_a_moved_directory_pairs_file_by_file(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = GREETER.replace("Greeter", "Parter").replace("hi ", "bye ")
    seed(repo, {"old/__init__.py": "", "old/a.py": GREETER, "old/b.py": other})
    move(repo, "old", "new")
    assert run(repo, "check") == 0
    assert not capsys.readouterr().err


def test_a_finding_gone_elsewhere_does_not_offset_a_new_one(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    keep = "".join(f"x{n} = {n}\n" for n in range(20))
    seed(repo, {"core.py": GREETER + keep, "z.py": "def _f(): return 1\n"})
    write(repo, {"core.py": keep})
    move(repo, "z.py", "y.py")
    write(repo, {"other.py": GREETER})
    assert run(repo, "check") == 1
    assert "(stateless-single-method, pkg.other, Greeter)" in capsys.readouterr().err


def test_a_finding_removed_from_a_renamed_module_keeps_its_old_name(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    keep = "".join(f"x{n} = {n}\n" for n in range(20))
    seed(repo, {"core.py": GREETER + keep})
    move(repo, "core.py", "kernel.py")
    write(repo, {"kernel.py": keep})
    report = json.loads(scan(repo, capsys, "--json"))
    assert report["tier1"] == {
        "added": [],
        "removed": [{**KEY, "module": "pkg.core"}],
    }


@pytest.mark.parametrize(
    "statement", ["import pkg.adapters.{name}", "from pkg.adapters import {name}"]
)
def test_an_import_of_a_renamed_module_is_the_same_finding(
    repo: Path, capsys: pytest.CaptureFixture[str], statement: str
) -> None:
    rings(repo)
    files = {
        "domain/model.py": statement.format(name="disk") + "\n",
        "adapters/disk.py": "def _f(): return 1\n",
    }
    seed(repo, files)
    move(repo, "adapters/disk.py", "adapters/volume.py")
    write(repo, {"domain/model.py": statement.format(name="volume") + "\n"})
    assert run(repo, "check") == 0
    assert not capsys.readouterr().err


def test_a_rename_carries_one_misplaced_class_and_no_copy_of_it(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {"stock.py": STOCK, "shop.py": SHOP.format(name="Shop")})
    move(repo, "stock.py", "store.py")
    for new, user in (("store", "Shop"), ("shelf", "Depot")):
        text = SHOP.format(name=user).replace("pkg.stock", f"pkg.{new}")
        write(repo, {f"{new}.py": STOCK, f"{user.lower()}.py": text})
    assert run(repo, "check") == 1
    err = capsys.readouterr().err
    assert "(misplaced-class, pkg.shelf, Stock)" in err
    assert "pkg.store" not in err


def test_a_run_that_cannot_read_renames_fails(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    renamed(repo)

    def refuse(*_: object) -> None:
        raise GitError("git diff against the base failed")

    monkeypatch.setattr(GitRepo, "changes_since", refuse)
    assert run(repo, "check") == 2
    assert "git diff against" in capsys.readouterr().err


def test_renaming_the_scanned_directory_adds_no_finding(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    use = USE.format(module="core")
    seed(repo, {"__init__.py": "", "core.py": GREETER, "use.py": use})
    git(repo, "mv", "pkg", "lib")
    moved = use.replace("pkg.", "lib.")
    (repo / "lib" / "use.py").write_text(moved)
    assert main(["design", "check", str(repo / "lib"), "--base-ref", "base"]) == 0
    assert not capsys.readouterr().err


FILLER = "".join(f"x{n} = {n}\n" for n in range(20))


def test_a_new_directory_carries_only_the_renamed_files(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unrelated = "import os\n\nLIMIT = os.sep\n\n\nclass Greeter:\n"
    unrelated += "    def farewell(self, a: int) -> int:\n        return a * 7\n"
    seed(repo, {"x.py": GREETER, "z.py": FILLER})
    (repo / "lib").mkdir()
    git(repo, "mv", "pkg/z.py", "lib/z.py")
    (repo / "lib" / "x.py").write_text(unrelated)
    git(repo, "add", "lib/x.py")
    (repo / "out").mkdir()
    git(repo, "mv", "lib", "out/pkg")
    assert main(["design", "check", str(repo / "out/pkg"), "--base-ref", "base"]) == 1
    assert "(stateless-single-method, pkg.x, Greeter)" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("body", "imported", "code"),
    [
        ("def disk():\n    return 1\n", "disk", 0),
        (
            "def disk():\n    return 1\n\n\ndef volume():\n    return 2\n",
            "volume",
            1,
        ),
    ],
    ids=["same-object", "another-object"],
)
def test_an_object_named_like_its_module_is_not_renamed_with_it(
    repo: Path,
    capsys: pytest.CaptureFixture[str],
    body: str,
    imported: str,
    code: int,
) -> None:
    rings(repo)
    before = "from pkg.adapters.disk import disk\n"
    seed(repo, {"domain/model.py": before, "adapters/disk.py": body + FILLER})
    move(repo, "adapters/disk.py", "adapters/volume.py")
    after = f"from pkg.adapters.volume import {imported}\n"
    write(repo, {"domain/model.py": after})
    assert run(repo, "check") == code
    refused = f"(layer-import, pkg.domain.model, {imported})"
    assert (refused in capsys.readouterr().err) is bool(code)


def test_a_rename_that_misplaces_a_class_is_refused(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rings(repo)
    shop = SHOP.format(name="Shop").replace("pkg.stock", "pkg.domain.stock")
    seed(repo, {"domain/stock.py": STOCK, "adapters/shop.py": shop})
    move(repo, "domain/stock.py", "adapters/stock.py")
    write(repo, {"adapters/shop.py": shop.replace("domain.stock", "adapters.stock")})
    assert run(repo, "check") == 1
    refused = capsys.readouterr().err
    assert "(misplaced-class, pkg.adapters.stock, Stock)" in refused


def test_two_swapped_files_are_not_renames_to_git(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed(repo, {"a.py": GREETER, "b.py": FILLER})
    move(repo, "a.py", "held.py")
    move(repo, "b.py", "a.py")
    move(repo, "held.py", "b.py")
    assert run(repo, "check") == 1
    assert "(stateless-single-method, pkg.b, Greeter)" in capsys.readouterr().err


def test_a_renamed_module_that_repeats_a_class_name_is_refused(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wide = "class Greeter:\n    def greet(self, a, b, c, d, e, f):\n"
    wide += "        return a\n"
    seed(repo, {"core.py": wide})
    move(repo, "core.py", "kernel.py")
    write(repo, {"kernel.py": wide + wide})
    assert run(repo, "check") == 1
    assert "1 added gate-capable finding(s)" in capsys.readouterr().err


def test_a_module_linked_from_outside_the_repository_is_not_added(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    outside = repo.parent / (repo.name + "-shared.py")
    outside.write_text(GREETER)
    (repo / "pkg" / "shared.py").symlink_to(outside)
    seed(repo, {"__init__.py": ""})
    git(repo, "add", "pkg/shared.py")
    git(repo, "commit", "-qm", "link")
    git(repo, "tag", "-f", "base")
    assert run(repo, "check") == 0
    assert not capsys.readouterr().err
