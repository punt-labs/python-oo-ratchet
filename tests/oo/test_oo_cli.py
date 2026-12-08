"""How ``oo-ratchet oo <verb>`` turns its words into gate options, plus a CLI
entry-point test against a real git fixture -- module-level `slow`, see the
marker rationale below."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.gate_command import GateCommand
from tests.programs import program

if TYPE_CHECKING:
    from collections.abc import Callable

    from oo_ratchet.gate_options import GateOptions

# Shares a real git-tmp-repo fixture with test_oo_ratchet.py -- see the
# marker rationale there and the measured timing in TESTING.md.
pytestmark = pytest.mark.slow

GOOD = '''from __future__ import annotations


class Widget:
    """A widget."""

    _n: int

    def __new__(cls, n: int) -> "Widget":
        self = super().__new__(cls)
        self._n = n
        return self

    def label(self) -> str:
        return "pos"
'''


@pytest.fixture
def parsed(monkeypatch: pytest.MonkeyPatch) -> Callable[..., GateOptions]:
    """Return a function that runs ``oo-ratchet ARGV`` and returns its options.

    The gate itself does not run: the options it would be given are kept.
    """
    seen: list[GateOptions] = []

    def keep(_command: GateCommand, options: GateOptions, *_rest: object) -> int:
        seen.append(options)
        return 0

    monkeypatch.setattr(GateCommand, "main", keep)

    def run(*argv: str) -> GateOptions:
        assert main(list(argv)) == 0
        return seen.pop()

    return run


class TestVerbOptions:
    """Each verb sets its own action field and passes its options through."""

    def test_show_sets_no_action(self, parsed: Callable[..., GateOptions]) -> None:
        opts = parsed("oo", "show", "src/pkg")
        assert opts.anchor == Path("src/pkg")
        assert not opts.judges
        assert opts.base_ref is None
        assert not opts.require_base
        assert opts.justify == ""

    def test_check_with_base_ref_and_require(
        self, parsed: Callable[..., GateOptions]
    ) -> None:
        opts = parsed(
            "oo", "check", "src/pkg", "--base-ref", "abc123", "--require-base"
        )
        assert opts.check
        assert opts.base_ref == "abc123"
        assert opts.require_base

    def test_relax_and_justify(self, parsed: Callable[..., GateOptions]) -> None:
        opts = parsed(
            "oo", "relax", "src/pkg", "--file", "src/pkg/m.py", "--justify", "ok"
        )
        assert opts.relax == "src/pkg/m.py"
        assert opts.justify == "ok"

    def test_allow_ci_write_and_source(
        self, parsed: Callable[..., GateOptions]
    ) -> None:
        opts = parsed("oo", "reconcile", "src", "--allow-ci-write", "--source", "vox-1")
        assert opts.reconcile
        assert opts.allow_ci_write
        assert opts.source == "vox-1"

    def test_audit_log_and_per_file(self, parsed: Callable[..., GateOptions]) -> None:
        assert parsed("oo", "audit", "src").audit_completeness
        assert parsed("oo", "log", "src").log
        assert parsed("oo", "show", "src", "--per-file").threshold

    def test_json_reaches_only_the_native_view(
        self, parsed: Callable[..., GateOptions]
    ) -> None:
        assert parsed("oo", "show", "src", "--json").json
        assert not parsed("oo", "check", "src", "--json").json


class TestOneActionPerCall:
    """A verb is the one action: another action's flag is a usage error."""

    @pytest.mark.parametrize(
        "argv",
        [
            ["oo", "check", "src", "--update"],
            ["oo", "relax", "src", "--file", "src/m.py", "--reconcile"],
            ["oo", "check", "src", "--log"],
            ["oo", "show", "src", "--check"],
        ],
    )
    def test_a_second_action_is_refused(
        self, argv: list[str], parsed: Callable[..., GateOptions]
    ) -> None:
        del parsed  # the gate must not run
        assert main(argv) == 2


class TestMainEntry:
    """The entry point scores and returns an exit code."""

    def test_json_mode_returns_zero_for_clean_tree(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        subprocess.run(
            [program("git"), "init", "-q", "-b", "main"], cwd=tmp_path, check=True
        )
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "good.py").write_text(GOOD)
        monkeypatch.chdir(tmp_path)
        assert main(["oo", "show", "sub", "--json"]) == 0

    def test_missing_target_is_an_input_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        assert main(["oo", "show", "does-not-exist", "--json"]) == 2
