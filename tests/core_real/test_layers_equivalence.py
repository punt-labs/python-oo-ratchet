"""The layers gate on the shared core gives the answers the per-gate code gave.

Each scenario builds a real git repository and runs ``oo-ratchet layers <verb>``
step by step. Every step's exit code, output and state files (timestamps, commit
hashes and the repository path masked) must equal ``layers_golden.json``, and
each step also states the exit code it expects. The output is stdout and stderr
without the diagnostic log lines echoed to stderr, which carry a clock time.

The golden file is the output of the previous implementation. Commit 1f8a8ae ran
every step through both that implementation (``layers.ratchet``, ``layers.writer``
and their git, baseline and audit adapters) and the core's ``EdgeGate``, from the
same repository state, and the two agreed on all 61 steps byte for byte; the
file was recorded from that run before the old code was deleted.

When the command line moved to ``oo-ratchet <noun> <verb>``, every step kept its
exit code and its state files. What changed in the output: the advice names the
verb (``layers update``) instead of the old flag, and a usage error is Typer's
one ``oo-ratchet: error: ...`` line instead of argparse's usage block.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main
from tests.layers_repo import BAD_KERNEL, BAD_SERVICE, PYPROJECT, LayersRepo

pytestmark = pytest.mark.slow

GOLDEN = json.loads(Path(__file__).with_name("layers_golden.json").read_text())
STATE = (
    ".punt-labs/oo-ratchet/layers-baseline.json",
    ".punt-labs/oo-ratchet/layers-audit.jsonl",
)
STAMP = re.compile(r'("ts":)"[^"]*"')
HASH = re.compile(r"\b[0-9a-f]{7,40}\b")
LOG_LINE = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \[[A-Z]+\] ")
WIDE = PYPROJECT.replace('imports = ["kernel"]', 'imports = ["kernel", "cli"]', 1)
FIXED = '[tool.oo-ratchet.layers]\nentry = ["app.cli"]\ndomain = ["app.domain"]\n'
NEW_PACKAGE = "import fresh.service\n"


class Bench:
    """Run each step through the CLI and compare it with the recorded answer."""

    def __init__(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str], name: str
    ) -> None:
        self.repo = repo
        self.capsys = capsys
        self.expected: list[dict[str, object]] = GOLDEN[name]
        self.steps = 0

    def step(self, verb: str, *argv: str, code: int, on: Path | None = None) -> str:
        """Run ``layers VERB``, compare with the recorded step, return its output."""
        src = str(on or self.repo.root / "src" / "app")
        self.capsys.readouterr()
        status = main(["layers", verb, src, *argv])
        raw = self.capsys.readouterr()
        got = {
            "code": status,
            "out": self._mask(raw.out + self._without_log(raw.err), src),
            "state": self._state(src),
        }
        want = {k: v for k, v in self.expected[self.steps].items() if k != "argv"}
        assert got == want, f"step {self.steps}: {argv}"
        assert status == code, got["out"]
        self.steps += 1
        return str(got["out"])

    def finish(self) -> None:
        """Fail if the recording holds steps the scenario did not run."""
        assert self.steps == len(self.expected)

    @staticmethod
    def _without_log(err: str) -> str:
        """Return stderr without the diagnostic log lines echoed to it."""
        return "".join(
            ln for ln in err.splitlines(keepends=True) if not LOG_LINE.match(ln)
        )

    def _mask(self, text: str, src: str) -> str:
        text = text.replace(src, "<SRC>").replace(str(self.repo.root), "<ROOT>")
        return HASH.sub("<SHA>", text)

    def _state(self, src: str) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for name in STATE:
            path = self.repo.root / name
            text = STAMP.sub(r'\1"T"', path.read_text()) if path.exists() else None
            out[name] = None if text is None else self._mask(text, src)
        return out


@pytest.fixture
def bench(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str], request: pytest.FixtureRequest
) -> Iterator[Bench]:
    name = request.node.nodeid.split("::", 1)[1]
    bench = Bench(repo, capsys, name)
    yield bench
    bench.finish()


class TestFirstAdoption:
    """No baseline anywhere: a violation fails, a clean tree passes, update adopts."""

    def test_violation_without_a_baseline_fails(self, bench: Bench) -> None:
        out = bench.step("check", code=1)
        assert "app.kernel -> app.service" in out

    def test_clean_tree_without_a_baseline_passes(self, bench: Bench) -> None:
        bench.repo.edit("kernel", "")
        out = bench.step("check", code=0)
        assert out.startswith("PASS: 4 modules scanned")

    def test_update_adopts_then_check_passes(self, bench: Bench) -> None:
        bench.step("update", code=0)
        bench.repo.commit_as_origin_main()
        out = bench.step("check", code=0)
        assert "1 baselined layer violations" in out

    def test_update_records_the_source(self, bench: Bench) -> None:
        bench.repo.commit_as_origin_main()
        bench.step("update", "--source", "PR-7", code=0)


class TestChanges:
    """Regression, improvement and unchanged, against a committed base."""

    def test_new_violation_fails_check_and_update(self, bench: Bench) -> None:
        bench.repo.adopt()
        bench.repo.commit_as_origin_main()
        bench.repo.edit("service", BAD_SERVICE)
        assert "app.service -> app.cli" in bench.step("check", code=1)
        bench.step("update", code=1)

    def test_unchanged_tree_passes(self, bench: Bench) -> None:
        bench.repo.adopt()
        bench.repo.commit_as_origin_main()
        bench.step("check", code=0)

    def test_fix_is_stale_until_update_then_passes(self, bench: Bench) -> None:
        bench.repo.adopt()
        bench.repo.commit_as_origin_main()
        bench.repo.edit("kernel", "")
        assert "no longer violate" in bench.step("check", code=1)
        bench.step("update", code=0)
        bench.step("check", code=0)

    def test_baseline_hand_grown_past_the_base_fails(self, bench: Bench) -> None:
        bench.repo.adopt()
        bench.repo.commit_as_origin_main()
        bench.repo.edit("service", BAD_SERVICE)
        grown = {"app.kernel": ["app.service"], "app.service": ["app.cli"]}
        bench.repo.baseline.write_text(json.dumps(grown, indent=2))
        assert "did not" in bench.step("check", code=1)

    def test_renamed_module_is_a_new_edge_and_a_stale_one(self, bench: Bench) -> None:
        bench.repo.adopt()
        bench.repo.commit_as_origin_main()
        bench.repo.edit("kernel", "")
        bench.repo.write("src/app/core.py", BAD_KERNEL)
        bench.step("check", code=1)
        bench.step("update", code=1)

    def test_check_names_the_base_with_an_explicit_ref(self, bench: Bench) -> None:
        sha = bench.repo.commit_as_origin_main()
        bench.step("update", code=0)
        bench.repo.commit()
        bench.step("check", "--base-ref", sha, code=0)


class TestBases:
    """Missing, stale and pre-adoption bases fail closed; adoption bootstraps."""

    def test_unresolvable_base_with_require_base_fails(self, bench: Bench) -> None:
        bench.repo.edit("kernel", "")
        bench.step("check", "--require-base", code=1)

    def test_unresolvable_base_with_a_baseline_fails(self, bench: Bench) -> None:
        bench.step("update", code=0)
        bench.step("check", code=1)

    def test_bad_base_ref_fails(self, bench: Bench) -> None:
        bench.step("update", code=0)
        bench.step("check", "--base-ref", "nope", code=1)
        bench.step("check", "--base-ref", "nope", "--require-base", code=1)

    def test_base_before_adoption_fails_when_main_has_the_baseline(
        self, bench: Bench
    ) -> None:
        old = bench.repo.commit_as_origin_main()
        bench.step("update", code=0)
        bench.repo.commit_as_origin_main()
        bench.step("check", "--base-ref", old, code=1)

    def test_base_before_adoption_passes_when_main_lacks_it(self, bench: Bench) -> None:
        old = bench.repo.commit_as_origin_main()
        bench.step("update", code=0)
        bench.step("check", "--base-ref", old, code=0)

    def test_tripwire_bootstraps_the_adoption_commit(self, bench: Bench) -> None:
        old = bench.repo.commit_as_origin_main()
        bench.step("update", code=0)
        bench.step("check", "--base-ref", old, "--tripwire", code=0)

    def test_tripwire_without_a_baseline_fails(self, bench: Bench) -> None:
        old = bench.repo.commit_as_origin_main()
        bench.repo.edit("kernel", "")
        bench.step("check", "--base-ref", old, "--tripwire", code=1)

    def test_tree_without_the_base_baseline_fails(self, bench: Bench) -> None:
        bench.step("update", code=0)
        bench.repo.commit_as_origin_main()
        bench.repo.baseline.unlink()
        bench.step("check", code=1)

    def test_new_package_at_the_base_is_adopted(self, bench: Bench) -> None:
        bench.repo.commit_as_origin_main()
        bench.repo.write("src/fresh/__init__.py", "")
        bench.repo.write("src/fresh/kernel.py", NEW_PACKAGE)
        bench.repo.write("src/fresh/service.py", "")
        bench.repo.write("src/fresh/cli.py", "")
        on = bench.repo.root / "src" / "fresh"
        bench.step("check", code=1, on=on)
        bench.step("update", code=0, on=on)


class TestPolicy:
    """A widened layer policy fails unless the change lands alone."""

    def test_widening_fails_and_can_be_accepted(self, bench: Bench) -> None:
        bench.repo.edit("kernel", "")
        bench.repo.adopt()
        bench.repo.commit_as_origin_main()
        bench.repo.write("pyproject.toml", WIDE)
        assert "widened" in bench.step("check", code=1)
        bench.step("check", "--allow-config-change", code=0)

    def test_config_missing_at_the_base_fails(self, bench: Bench) -> None:
        bench.repo.edit("kernel", "")
        bench.repo.write("pyproject.toml", "[tool.other]\n")
        bench.repo.write(".punt-labs/oo-ratchet/layers-baseline.json", "{}\n")
        bench.repo.commit_as_origin_main()
        bench.repo.write("pyproject.toml", PYPROJECT)
        assert "no layer config at the base" in bench.step("check", code=1)


class TestPurity:
    """Domain IO imports are edges; only --allow-config-change may add them."""

    def _fixed(self, bench: Bench, domain: str) -> None:
        repo = bench.repo
        repo.write("pyproject.toml", FIXED)
        repo.write("src/app/domain.py", domain)
        repo.write("src/app/cli.py", "import app.domain\n")
        (repo.root / "src/app/kernel.py").unlink()
        (repo.root / "src/app/service.py").unlink()

    def test_new_io_import_fails_and_is_refused_by_update(self, bench: Bench) -> None:
        self._fixed(bench, "import subprocess\n")
        bench.repo.adopt()
        bench.repo.commit_as_origin_main()
        bench.repo.write("src/app/domain.py", "import subprocess\nimport socket\n")
        out = bench.step("check", code=1)
        assert "domain purity" in out
        assert "domain purity" in bench.step("update", code=1)

    def test_empty_baseline_adopts_an_io_edge(self, bench: Bench) -> None:
        self._fixed(bench, "X = 1\n")
        bench.repo.adopt()
        bench.repo.commit_as_origin_main()
        bench.repo.write("src/app/domain.py", "import subprocess\n")
        bench.step("update", code=0)

    def test_allow_config_change_accepts_the_io_edge(self, bench: Bench) -> None:
        self._fixed(bench, "import subprocess\n")
        bench.repo.adopt()
        bench.repo.commit_as_origin_main()
        bench.repo.write("src/app/domain.py", "import subprocess\nimport socket\n")
        bench.step("check", "--allow-config-change", code=1)
        bench.step("update", code=1)
        bench.step("update", "--allow-config-change", code=0)
        bench.repo.commit()
        bench.step("check", "--allow-config-change", code=0)
        bench.step("check", code=1)


class TestPackages:
    """The baseline file is shared; an update keeps other packages' rows."""

    def test_rows_of_other_packages_survive_and_dead_ones_retire(
        self, bench: Bench
    ) -> None:
        repo = bench.repo
        repo.write("src/other/__init__.py", "")
        repo.write("src/other/kernel.py", "")
        repo.edit("kernel", "")
        repo.write(
            ".punt-labs/oo-ratchet/layers-baseline.json",
            '{"other.kernel": ["other.service"], "gone.a": ["gone.b"]}',
        )
        repo.commit_as_origin_main()
        bench.step("update", code=0)
        bench.step("check", code=0)


class TestRefusals:
    """Bad input, CI writes and corrupt state fail with a one-line message."""

    def test_missing_source_directory(self, bench: Bench) -> None:
        bench.step("check", code=2, on=bench.repo.root / "nowhere")

    def test_source_outside_a_repository(
        self,
        tmp_path_factory: pytest.TempPathFactory,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        loose = tmp_path_factory.mktemp("loose")
        pkg = loose / "app"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        (pkg / "a.py").write_text("")
        # The scratch directory may sit inside a checkout; stop git above it.
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(loose))
        assert main(["layers", "check", str(pkg)]) == 1
        assert "is not inside a git repository" in capsys.readouterr().out

    def test_missing_config(self, bench: Bench) -> None:
        bench.repo.write("pyproject.toml", "[tool.other]\n")
        bench.step("check", code=1)
        bench.step("update", code=1)

    def test_unassigned_module_is_refused(self, bench: Bench) -> None:
        bench.repo.write("src/app/stray.py", "")
        assert "unassigned module" in bench.step("check", code=1)
        bench.step("update", code=1)

    def test_ci_write_is_refused_without_the_flag(
        self, bench: Bench, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        bench.step("update", code=1)
        bench.step("update", "--allow-ci-write", code=0)

    def test_corrupt_in_tree_baseline(self, bench: Bench) -> None:
        bench.repo.baseline.write_text("{")
        bench.step("check", code=1)
        bench.step("update", code=1)

    def test_wrong_shape_in_tree_baseline(self, bench: Bench) -> None:
        bench.repo.baseline.write_text('{"a": "b"}')
        bench.step("check", code=1)

    def test_corrupt_base_baseline(self, bench: Bench) -> None:
        bench.repo.baseline.write_text("{")
        bench.repo.commit_as_origin_main()
        bench.repo.baseline.write_text("{}")
        bench.step("check", code=1)

    def test_relax_is_not_a_flag_of_this_gate(self, bench: Bench) -> None:
        bench.step("relax", "--file", "app/kernel.py", code=2)

    def test_base_flags_need_check(self, bench: Bench) -> None:
        bench.step("update", "--tripwire", code=2)
        bench.step("show", "--allow-config-change", code=2)
