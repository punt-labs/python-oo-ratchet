"""A path the file system will not answer for is unreadable state, never absent.

Python 3.14's ``Path.exists``, ``is_file`` and ``is_dir`` return ``False`` when
``stat`` fails with a permission error, where 3.13 raised. Each test here
denies ``os.stat`` on one path, so it fails the same way on every Python
version: a config or baseline that cannot be checked must fail the gate, not
look missing and let it pass on defaults.
"""

from __future__ import annotations

import errno
import os
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from oo_ratchet.core.adapters import layertablefile
from oo_ratchet.core.adapters.auditview import AuditView
from oo_ratchet.core.adapters.edgefiles import JsonEdgeStore
from oo_ratchet.core.adapters.gatemode import GateMode
from oo_ratchet.core.adapters.jsonstore import AuditFile, JsonBaselineStore
from oo_ratchet.core.adapters.oostore import OoBaselineStore
from oo_ratchet.core.adapters.ootree import OoTree
from oo_ratchet.core.adapters.packagetrees import PackageTree
from oo_ratchet.core.adapters.presence import Presence, PresenceError
from oo_ratchet.core.adapters.pyprojectconfig import pyproject_table
from oo_ratchet.core.adapters.scoredtree import ScoredTree
from oo_ratchet.core.adapters.snapshot import WorkTree
from oo_ratchet.core.adapters.statefiles import OO_BASELINE, StateMigration
from oo_ratchet.core.adapters.tallyfiles import JsonLedger, JsonTallyStore
from oo_ratchet.core.domain.errors import BoundaryError, StateError
from oo_ratchet.core.domain.mode import Mode, ModeError
from oo_ratchet.core.domain.scores import Measurement
from oo_ratchet.coupling.config import CouplingConfig, CouplingConfigError
from oo_ratchet.sources import Sources
from oo_ratchet.suppression.listing import RuffIgnores
from oo_ratchet.suppression.pyproject import PyprojectError
from oo_ratchet.telemetry_settings import telemetry_config
from tests.conftest import GitSandbox

type Deny = Callable[[Path], Path]

NAMESPACE = '[tool.oo-ratchet]\nnamespace = "pkg"\n'
TELEMETRY_ON = "[tool.oo-ratchet]\ntelemetry = true\n"


@pytest.fixture
def deny(monkeypatch: pytest.MonkeyPatch) -> Iterator[Deny]:
    """Make ``os.stat`` and ``os.lstat`` refuse the paths a test names.

    A locked directory refuses both, so a reader that inspects an entry with
    ``lstat`` (``checkoutroot`` does, to see a dangling ``.git`` link) is
    refused as well.
    """
    denied: set[str] = set()
    real_stat, real_lstat = os.stat, os.lstat

    def stat(path: int | str | os.PathLike[str], **kwargs: Any) -> os.stat_result:
        name = path if isinstance(path, int) else os.fspath(path)
        if name in denied:
            raise PermissionError(errno.EACCES, "Permission denied", name)
        return real_stat(path, **kwargs)

    def lstat(path: str | os.PathLike[str], **kwargs: Any) -> os.stat_result:
        name = os.fspath(path)
        if name in denied:
            raise PermissionError(errno.EACCES, "Permission denied", name)
        return real_lstat(path, **kwargs)

    def add(path: Path) -> Path:
        denied.update({str(path), str(path.resolve())})
        return path

    monkeypatch.setattr(os, "stat", stat)
    monkeypatch.setattr(os, "lstat", lstat)
    yield add


def _file(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class _NoScores:
    results: tuple[dict[str, object], ...] = ()
    parse_errors: frozenset[str] = frozenset()


class TestConfigReaders:
    def test_gate_settings_table(self, tmp_path: Path, deny: Deny) -> None:
        path = deny(_file(tmp_path / "pyproject.toml", "[tool.oo-ratchet.oo]\n"))

        with pytest.raises(StateError, match="Permission denied"):
            pyproject_table(path)

    def test_per_file_ignores_count(self, tmp_path: Path, deny: Deny) -> None:
        text = '[tool.ruff.lint.per-file-ignores]\n"a.py" = ["E501"]\n'
        path = deny(_file(tmp_path / "pyproject.toml", text))

        with pytest.raises(PyprojectError, match="Permission denied"):
            RuffIgnores(WorkTree(path.parent), (PurePosixPath(),))

    def test_coupling_settings(self, tmp_path: Path, deny: Deny) -> None:
        deny(_file(tmp_path / "pyproject.toml"))

        with pytest.raises(CouplingConfigError, match="Permission denied"):
            CouplingConfig.load(tmp_path)

    def test_layer_table_search(self, tmp_path: Path, deny: Deny) -> None:
        _file(tmp_path / "pyproject.toml", "[tool.oo-ratchet.layers]\n")
        deny(_file(tmp_path / "pkg" / "pyproject.toml"))

        with pytest.raises(StateError, match="Permission denied"):
            layertablefile.nearest(tmp_path / "pkg")

    def test_namespace_settings(
        self, tmp_path: Path, deny: Deny, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for part in ("a", "b"):
            _file(tmp_path / part / "pkg" / "m.py")
        deny(_file(tmp_path / "pyproject.toml", NAMESPACE))
        monkeypatch.chdir(tmp_path)

        with pytest.raises(OSError, match="Permission denied"):
            Sources.select(["a/pkg", "b/pkg"], None)

    def test_namespace_search_stops_at_an_unanswerable_repository_marker(
        self, tmp_path: Path, deny: Deny, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for part in ("a", "b"):
            _file(tmp_path / "repo" / part / "pkg" / "m.py")
        _file(tmp_path / "pyproject.toml", NAMESPACE)
        deny(tmp_path / "repo" / ".git")
        monkeypatch.chdir(tmp_path / "repo")

        # checkoutroot cannot place the checkout, so the search stops with an
        # error naming the marker (exit 2 at the gate), never reads the parent.
        with pytest.raises(BoundaryError, match="Permission denied"):
            Sources.select(["a/pkg", "b/pkg"], None)


class TestStateFiles:
    def test_baseline(self, tmp_path: Path, deny: Deny) -> None:
        store = JsonBaselineStore(deny(_file(tmp_path / "baseline.json", "{}")))

        with pytest.raises(StateError, match="Permission denied"):
            store.exists()
        with pytest.raises(StateError, match="Permission denied"):
            store.rows()

    def test_oo_baseline(self, tmp_path: Path, deny: Deny) -> None:
        store = OoBaselineStore(deny(_file(tmp_path / "baseline.json", "{}")))

        with pytest.raises(StateError, match="Permission denied"):
            store.rows()

    def test_audit_log(self, tmp_path: Path, deny: Deny) -> None:
        path = deny(_file(tmp_path / "audit.jsonl"))

        with pytest.raises(StateError, match="Permission denied"):
            AuditFile(path).records()
        with pytest.raises(StateError, match="Permission denied"):
            AuditView(path, "oo").lines()

    def test_suppression_files(self, tmp_path: Path, deny: Deny) -> None:
        baseline = deny(_file(tmp_path / "baseline.json", "{}"))
        ledger = deny(_file(tmp_path / "relax.json", "{}"))

        with pytest.raises(StateError, match="Permission denied"):
            JsonTallyStore(baseline)
        with pytest.raises(StateError, match="Permission denied"):
            JsonLedger(ledger)

    def test_layers_baseline(self, tmp_path: Path, deny: Deny) -> None:
        path = deny(_file(tmp_path / "layers.json", "{}"))

        with pytest.raises(StateError, match="Permission denied"):
            JsonEdgeStore(path)

    def test_legacy_state_migration(self, tmp_path: Path, deny: Deny) -> None:
        deny(_file(tmp_path / OO_BASELINE.legacy, "{}"))

        with pytest.raises(StateError, match="Permission denied"):
            StateMigration(tmp_path, [OO_BASELINE]).legacy_files()

    def test_migration_clash_check(self, tmp_path: Path, deny: Deny) -> None:
        _file(tmp_path / OO_BASELINE.legacy, "{}")
        deny(OO_BASELINE.path(tmp_path))

        with pytest.raises(StateError, match="Permission denied"):
            StateMigration(tmp_path, [OO_BASELINE]).run()


class TestGateMode:
    """The mode lookup never reads an unanswerable pyproject as no pyproject."""

    @pytest.fixture
    def locked(
        self, git_sandbox: GitSandbox, deny: Deny, monkeypatch: pytest.MonkeyPatch
    ) -> GitSandbox:
        git_sandbox.write("pkg/__init__.py", "")
        git_sandbox.write("pyproject.toml", '[tool.oo-ratchet.oo]\nmode = "advise"\n')
        git_sandbox.commit("init")
        deny(git_sandbox.root / "pyproject.toml")
        monkeypatch.chdir(git_sandbox.root)
        return git_sandbox

    def test_oo_check_raises_the_promised_mode_error(self, locked: GitSandbox) -> None:
        with pytest.raises(ModeError, match="Permission denied"):
            GateMode.choose(locked.root / "pkg", "oo", None, check=True)

    def test_a_gate_that_reads_its_own_config_is_enforced(
        self, locked: GitSandbox
    ) -> None:
        chosen = GateMode.choose(locked.root / "pkg", "suppressions", None, check=True)

        assert chosen.mode is Mode.ENFORCE

    def test_an_unanswerable_layers_source_never_advises(
        self, git_sandbox: GitSandbox, deny: Deny, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        git_sandbox.write("pkg/__init__.py", "")
        git_sandbox.write(
            "pyproject.toml", '[tool.oo-ratchet.layers]\nmode = "advise"\n'
        )
        git_sandbox.commit("init")
        deny(git_sandbox.root / "pkg")
        monkeypatch.chdir(git_sandbox.root)

        chosen = GateMode.choose(git_sandbox.root / "pkg", "layers", "HEAD", check=True)

        assert chosen.mode is Mode.ENFORCE


class TestSourceTrees:
    def test_scored_tree_never_calls_an_unanswerable_file_deleted(
        self, tmp_path: Path, deny: Deny
    ) -> None:
        deny(_file(tmp_path / "pkg" / "m.py"))

        with pytest.raises(StateError, match="Permission denied"):
            ScoredTree(
                tmp_path, Measurement(()), tmp_path, lambda _s, _r: Measurement(())
            ).exists("pkg/m.py")
        with pytest.raises(StateError, match="Permission denied"):
            OoTree(
                tmp_path,
                _NoScores(),  # type: ignore[arg-type]
                (),
                tmp_path,
                lambda _s, _r: _NoScores(),  # type: ignore[arg-type,return-value]
            ).exists("pkg/m.py")

    def test_working_tree_listing(self, git_sandbox: GitSandbox, deny: Deny) -> None:
        git_sandbox.write("pkg/__init__.py", "")
        git_sandbox.commit("init")
        deny(git_sandbox.root / "pkg" / "__init__.py")

        with pytest.raises(StateError, match="Permission denied"):
            PackageTree.working(git_sandbox.root)


class TestTelemetry:
    """An unanswerable setting turns capture off; it never raises."""

    @pytest.fixture(autouse=True)
    def _no_env_switch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in ("PUNT_TELEMETRY", "OO_RATCHET_TELEMETRY"):
            monkeypatch.delenv(name, raising=False)

    def test_settings_file(self, tmp_path: Path, deny: Deny) -> None:
        deny(_file(tmp_path / "pyproject.toml", TELEMETRY_ON))

        assert telemetry_config(tmp_path).enabled is False

    def test_repository_marker(self, tmp_path: Path, deny: Deny) -> None:
        deny(tmp_path / ".git")

        assert telemetry_config(tmp_path).enabled is False


class TestPresence:
    def test_missing_path_is_absent(self, tmp_path: Path) -> None:
        probe = Presence(tmp_path / "nothing")

        assert (probe.exists(), probe.is_file(), probe.is_dir()) == (False,) * 3

    def test_path_under_a_file_is_absent(self, tmp_path: Path) -> None:
        probe = Presence(_file(tmp_path / "f") / "child")  # ENOTDIR

        assert probe.exists() is False

    def test_file_and_directory(self, tmp_path: Path) -> None:
        file, folder = Presence(_file(tmp_path / "f")), Presence(tmp_path)

        assert (file.exists(), file.is_file(), file.is_dir()) == (True, True, False)
        assert (folder.exists(), folder.is_file(), folder.is_dir()) == (
            True,
            False,
            True,
        )

    def test_dangling_symlink_is_absent(self, tmp_path: Path) -> None:
        (tmp_path / "link").symlink_to(tmp_path / "gone")

        assert Presence(tmp_path / "link").exists() is False

    @pytest.mark.parametrize("ask", ["exists", "is_file", "is_dir"])
    def test_a_denied_stat_raises_unreadable_state(
        self, tmp_path: Path, deny: Deny, ask: str
    ) -> None:
        probe = Presence(deny(_file(tmp_path / "f")))

        with pytest.raises(PresenceError, match="cannot tell whether") as caught:
            getattr(probe, ask)()

        assert isinstance(caught.value, StateError)
        assert isinstance(caught.value, OSError)
        assert isinstance(caught.value.__cause__, PermissionError)
