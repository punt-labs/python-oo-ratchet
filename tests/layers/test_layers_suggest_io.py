"""``layers suggest`` counts the IO libraries the gate's short list leaves out."""

from __future__ import annotations

import pytest

from oo_ratchet.core.domain.io_libraries import DOMAIN_IO
from oo_ratchet.layers.suggest_facts import SUGGEST_IO
from tests.layers.test_layers_suggest import start
from tests.layers.test_layers_suggest_intent import (
    conflicts,
    package,
    ring_of,
    ringed,
)
from tests.layers_repo import LayersRepo

FIXED = """\
[tool.oo-ratchet.layers]
entry = ["app.cli"]
domain = ["app.domain"]
"""
CONFIGURED = '[tool.oo-ratchet.suggest]\nio = ["picamera"]\n'


def domain_module(repo: LayersRepo, body: str) -> None:
    """Start a package with one domain module holding ``body``."""
    package(repo, {"domain/__init__.py": "", "domain/m.py": body})


def configure(repo: LayersRepo, table: str) -> None:
    """Append ``table`` to the repository's pyproject."""
    path = repo.root / "pyproject.toml"
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    repo.write("pyproject.toml", f"{before}\n{table}")


class TestBuiltInIoLibraries:
    """A module importing hardware, network or process code is never pure."""

    @pytest.mark.parametrize(
        "library",
        [
            "socket",
            "ssl",
            "signal",
            "subprocess",
            "shutil",
            "tempfile",
            "sqlite3",
            "http.client",
            "urllib.request",
            "socketserver",
            "selectors",
            "ftplib",
            "smtplib",
            "uvicorn",
            "websockets",
            "httpx",
            "requests",
            "sounddevice",
            "pydub",
            "mutagen",
            "boto3",
            "psycopg2",
            "psycopg_pool",
            "websocket",
            "serial_asyncio",
        ],
    )
    def test_domain_module_importing_it_is_a_conflict(
        self, repo: LayersRepo, library: str
    ) -> None:
        domain_module(repo, f"import {library}\n")
        out = repo.run("suggest")[1]
        assert ring_of(out, "app.domain.m") != "domain"
        assert any(f"app.domain.m -> {library}" in x for x in conflicts(out))

    @pytest.mark.parametrize(
        "library", ["asyncio", "threading", "urllib.parse", "http"]
    )
    def test_pure_or_concurrency_library_is_not_io(
        self, repo: LayersRepo, library: str
    ) -> None:
        domain_module(repo, f"import {library}\n")
        out = repo.run("suggest")[1]
        assert ring_of(out, "app.domain.m") == "domain"


class TestTheGateCountsFewer:
    """The extra libraries are suggest's alone: the gate's verdict does not move."""

    def test_suggest_extends_the_gate_list(self) -> None:
        shared = len(DOMAIN_IO.names)
        assert SUGGEST_IO.names[:shared] == DOMAIN_IO.names
        assert len(SUGGEST_IO.names) > shared

    def test_layers_check_output_is_unchanged(self, repo: LayersRepo) -> None:
        repo.write("pyproject.toml", FIXED)
        repo.write("src/app/domain.py", "X = 1\n")
        repo.write("src/app/cli.py", "import app.domain\n")
        (repo.root / "src/app/kernel.py").unlink()
        (repo.root / "src/app/service.py").unlink()
        repo.adopt()
        before = repo.run("check")
        extra = [n for n in SUGGEST_IO.names if n not in DOMAIN_IO.names]
        repo.write("src/app/domain.py", "".join(f"import {n}\n" for n in extra))
        assert before[0] == 0
        assert repo.run("check") == before


class TestConfiguredIoLibraries:
    """``[tool.oo-ratchet.suggest] io`` adds to the built-in libraries."""

    def test_configured_library_is_counted(self, repo: LayersRepo) -> None:
        domain_module(repo, "from picamera import PiCamera\n")
        configure(repo, CONFIGURED)
        out = repo.run("suggest")[1]
        assert ring_of(out, "app.domain.m") != "domain"
        assert any("app.domain.m -> picamera" in x for x in conflicts(out))

    def test_built_in_libraries_still_count(self, repo: LayersRepo) -> None:
        domain_module(repo, "import socket\n")
        configure(repo, CONFIGURED)
        assert ring_of(repo.run("suggest")[1], "app.domain.m") != "domain"

    @pytest.mark.parametrize(
        "name", ["picamera ", "picamera.", "picamera.*", " ", "a..b", "py-serial"]
    )
    def test_a_name_that_is_not_a_dotted_identifier_fails_and_is_named(
        self, repo: LayersRepo, name: str
    ) -> None:
        start(repo)
        configure(repo, f'[tool.oo-ratchet.suggest]\nio = ["{name}"]\n')
        code, out = repo.run("suggest")
        assert code == 1
        assert f"[tool.oo-ratchet.suggest] io: {name!r} is not a module name" in out

    def test_a_name_inside_the_scanned_package_is_not_listed_as_counted(
        self, repo: LayersRepo
    ) -> None:
        domain_module(repo, "")
        table = '[tool.oo-ratchet.suggest]\nio = ["app.domain.m", "picamera"]\n'
        configure(repo, table)
        header = repo.run("suggest")[1].split("\n[tool.oo-ratchet.layers]\n")[0]
        assert "picamera" in header
        assert "app.domain.m" not in header

    @pytest.mark.parametrize("value", ['"picamera"', '[""]', "[1]"])
    def test_a_value_that_is_not_a_list_of_names_fails(
        self, repo: LayersRepo, value: str
    ) -> None:
        start(repo)
        configure(repo, f"[tool.oo-ratchet.suggest]\nio = {value}\n")
        code, out = repo.run("suggest")
        assert code == 1
        assert "[tool.oo-ratchet.suggest] io must be a list" in out


class TestWhatWasCounted:
    """The header says which libraries "reaches no IO" was judged against."""

    def test_header_names_built_in_and_configured_libraries(
        self, repo: LayersRepo
    ) -> None:
        domain_module(repo, "")
        configure(repo, CONFIGURED)
        out = repo.run("suggest")[1]
        header = out.split("\n[tool.oo-ratchet.layers]\n")[0]
        assert "# IO counted:" in header
        for name in ("sounddevice", "socket", "picamera", "open()", "Path"):
            assert name in header
        assert all(line.startswith("#") for line in header.splitlines())
        assert any("reaches no IO" in x for x in ringed(out))
