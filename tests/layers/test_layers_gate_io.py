"""The layers gate and ``domain-io`` count the IO libraries ``suggest`` counts."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.layers_repo import LayersRepo

FIXED = """\
[tool.oo-ratchet.layers]
entry = ["app", "app.cli"]
application = ["app.service"]
domain = ["app.kernel"]
"""
CONFIGURED = FIXED + '\n[tool.oo-ratchet.suggest]\nio = ["picamera"]\n'
DECLARED = """\
[tool.oo-ratchet.layers.domain]
prefixes = ["kernel"]
imports = []

[tool.oo-ratchet.layers.application]
prefixes = ["service"]
imports = ["domain"]

[tool.oo-ratchet.layers.entry]
prefixes = ["cli"]
imports = ["domain", "application"]
"""
FLAG = "--allow-config-change"
BASE = ("--base-ref", "HEAD", "--require-base")


def adopted(repo: LayersRepo, policy: str, kernel: str = "X = 1\n") -> None:
    """Commit a package whose domain module is ``kernel``, with its baseline."""
    repo.write("pyproject.toml", policy)
    repo.edit("kernel", kernel)
    repo.adopt()
    repo.commit_as_origin_main()


def domain_io(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> list[str]:
    """Return the symbols of the ``domain-io`` findings of the package."""
    capsys.readouterr()
    assert main(["design", "list", str(repo.root / "src/app"), "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)["findings"]
    return [row["symbol"] for row in rows if row["rule"] == "domain-io"]


class TestBuiltInLibraries:
    """A domain module importing a third-party IO library fails."""

    @pytest.mark.parametrize("library", ["sounddevice", "uvicorn", "http.client"])
    def test_the_gate_refuses_the_import(self, repo: LayersRepo, library: str) -> None:
        adopted(repo, FIXED)
        assert repo.run("check", *BASE)[0] == 0
        repo.edit("kernel", f"import {library}\n")
        code, out = repo.run("check", *BASE)
        assert code == 1
        assert f"app.kernel -> {library}" in out

    @pytest.mark.parametrize("library", ["sounddevice", "uvicorn", "http.client"])
    def test_the_design_check_reports_the_import(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str], library: str
    ) -> None:
        adopted(repo, FIXED, f"import {library}\n")
        assert domain_io(repo, capsys) == [library]

    @pytest.mark.parametrize("library", ["asyncio", "threading", "urllib.parse"])
    def test_a_library_that_does_no_io_passes(
        self, repo: LayersRepo, library: str
    ) -> None:
        adopted(repo, FIXED)
        repo.edit("kernel", f"import {library}\n")
        assert repo.run("check", *BASE)[0] == 0


class TestConfiguredLibraries:
    """The ``io`` key names more libraries, for the gate as for ``suggest``."""

    def test_the_gate_refuses_a_configured_library(self, repo: LayersRepo) -> None:
        adopted(repo, CONFIGURED)
        repo.edit("kernel", "from picamera import PiCamera\n")
        code, out = repo.run("check", *BASE)
        assert code == 1
        assert "app.kernel -> picamera" in out

    def test_the_design_check_reports_a_configured_library(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        adopted(repo, CONFIGURED, "import picamera\n")
        assert domain_io(repo, capsys) == ["picamera"]

    def test_a_module_of_the_scanned_package_is_never_io(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        own = CONFIGURED.replace('"picamera"', '"app.kernel"')
        layers = own.replace('domain = ["app.kernel"]', 'domain = ["app.kernel*"]')
        adopted(repo, layers)
        repo.edit("kernel_b", "import app.kernel\n")
        code, out = repo.run("check", *BASE)
        assert code == 0, out
        assert domain_io(repo, capsys) == []

    def test_a_library_nobody_named_passes(self, repo: LayersRepo) -> None:
        adopted(repo, FIXED)
        repo.edit("kernel", "import picamera\n")
        assert repo.run("check", *BASE)[0] == 0

    @pytest.mark.parametrize("value", ['"picamera"', '["py-serial"]', "[1]"])
    def test_an_invalid_name_fails_the_gate(self, repo: LayersRepo, value: str) -> None:
        adopted(repo, FIXED)
        table = f"\n[tool.oo-ratchet.suggest]\nio = {value}\n"
        repo.write("pyproject.toml", FIXED + table)
        code, out = repo.run("check", *BASE)
        assert code == 1
        assert "[tool.oo-ratchet.suggest] io" in out

    def test_an_unknown_key_beside_it_fails_the_gate(self, repo: LayersRepo) -> None:
        adopted(repo, FIXED)
        repo.write("pyproject.toml", CONFIGURED.replace("io =", "ios ="))
        code, out = repo.run("check", *BASE)
        assert code == 1
        assert "[tool.oo-ratchet.suggest] unknown key 'ios'" in out

    def test_an_invalid_name_at_the_base_is_said_to_be_there(
        self, repo: LayersRepo
    ) -> None:
        adopted(repo, FIXED)
        repo.write("pyproject.toml", CONFIGURED.replace("picamera", "py-camera"))
        repo.commit()
        repo.write("pyproject.toml", CONFIGURED)
        code, out = repo.run("check", *BASE)
        assert code == 1
        assert ":pyproject.toml: [tool.oo-ratchet.suggest] io: 'py-camera'" in out

    def test_an_unscanned_package_of_the_same_namespace_is_counted(
        self, repo: LayersRepo
    ) -> None:
        policy = FIXED.replace('"app', '"acme.app').replace(
            "[tool.oo-ratchet.layers]",
            '[tool.oo-ratchet.suggest]\nio = ["acme.hw"]\n[tool.oo-ratchet.layers]',
        )
        repo.write("pyproject.toml", policy)
        for name in ("__init__", "cli", "service"):
            repo.write(f"ns/acme/app/{name}.py", "")
        repo.write("ns/acme/app/kernel.py", "import acme.app.service\nimport acme.hw\n")
        repo.commit()
        src = repo.root / "ns/acme"
        out = repo.run_on(src, "check", "--namespace", "acme")[1]
        assert "acme.app.kernel -> acme.hw  (domain -> io)" in out
        assert "acme.app.service  (domain -> io)" not in out

    def test_an_invalid_name_fails_the_gate_of_declared_layers(
        self, repo: LayersRepo
    ) -> None:
        repo.adopt()
        path = repo.root / "pyproject.toml"
        table = '\n[tool.oo-ratchet.suggest]\nio = "picamera"\n'
        repo.write("pyproject.toml", path.read_text(encoding="utf-8") + table)
        code, out = repo.run("check")
        assert code == 1
        assert "[tool.oo-ratchet.suggest] io" in out


class TestAChangedList:
    """Naming one more library is adopted once; dropping one is a wider policy."""

    def test_a_new_name_fails_until_the_edge_is_accepted(
        self, repo: LayersRepo
    ) -> None:
        adopted(repo, FIXED, "import os\nimport picamera\n")
        repo.write("pyproject.toml", CONFIGURED)
        assert repo.run("check", *BASE)[0] == 1
        assert repo.run("update")[0] == 1
        code, out = repo.run("update", FLAG)
        assert code == 0, out
        assert json.loads(repo.baseline.read_text()) == {
            "app.kernel": ["os", "picamera"]
        }
        assert repo.run("check", *BASE)[0] == 1
        assert repo.run("check", *BASE, FLAG)[0] == 0

    def test_a_dropped_name_fails_without_the_flag(self, repo: LayersRepo) -> None:
        adopted(repo, CONFIGURED)
        repo.write("pyproject.toml", FIXED)
        code, out = repo.run("check", *BASE)
        assert code == 1
        assert "layer 'domain' may now import picamera" in out
        assert repo.run("check", *BASE, FLAG)[0] == 0

    def test_a_dropped_name_another_name_covers_is_not_wider(
        self, repo: LayersRepo
    ) -> None:
        both = CONFIGURED.replace('"picamera"', '"picamera", "picamera.array"')
        adopted(repo, both)
        repo.write("pyproject.toml", CONFIGURED)
        code, out = repo.run("check", *BASE)
        assert code == 0, out

    def test_a_dropped_module_of_the_scanned_package_is_not_wider(
        self, repo: LayersRepo
    ) -> None:
        adopted(repo, CONFIGURED.replace("picamera", "app.kernel"))
        repo.write("pyproject.toml", FIXED)
        code, out = repo.run("check", *BASE)
        assert code == 0, out

    def test_a_dropped_name_is_not_wider_without_domain_modules(
        self, repo: LayersRepo
    ) -> None:
        table = FIXED.replace('domain = ["app.kernel"]', "domain = []").replace(
            '"app.service"', '"app.service", "app.kernel"'
        )
        adopted(repo, CONFIGURED.replace(FIXED, table))
        repo.write("pyproject.toml", table)
        code, out = repo.run("check", *BASE)
        assert code == 0, out

    def test_declared_layers_in_place_of_the_fixed_form_are_wider(
        self, repo: LayersRepo
    ) -> None:
        adopted(repo, FIXED)
        repo.write("pyproject.toml", DECLARED)
        code, out = repo.run("check", *BASE)
        assert code == 1
        assert "layer 'domain' may now import every IO library" in out
        code, out = repo.run("check", *BASE, FLAG)
        assert code == 0, out

    def test_a_dropped_parent_of_a_scanned_module_is_wider(
        self, repo: LayersRepo
    ) -> None:
        table = '[tool.oo-ratchet.layers]\nentry = ["acme.db.cli"]\n'
        table += 'domain = ["acme.db.kernel"]\n'
        repo.write(
            "pyproject.toml", f'{table}[tool.oo-ratchet.suggest]\nio = ["acme.db"]\n'
        )
        repo.write("ns/acme/db/cli.py", "")
        repo.write("ns/acme/db/kernel.py", "import os\n")
        src, scan = repo.root / "ns/acme", ("--namespace", "acme")
        assert repo.run_on(src, "update", *scan)[0] == 0
        repo.commit()
        assert repo.run_on(src, "check", *scan, *BASE)[0] == 0
        repo.write("pyproject.toml", table)
        code, out = repo.run_on(src, "check", *scan, *BASE)
        assert code == 1
        assert "layer 'domain' may now import acme.db" in out
