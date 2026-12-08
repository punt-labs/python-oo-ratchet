"""The command-line contract every ``oo-ratchet`` command keeps.

Help at every command path, the global flags before the noun or after the
verb, ``-v`` and ``-q``, one JSON value under ``--json``, a usage error for a
noun given without a verb, and shell completion.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

import pytest
import typer

from oo_ratchet import cli_run
from oo_ratchet.__main__ import app, main
from oo_ratchet.core.adapters.oogate import OoGate
from oo_ratchet.gates import GATES

if TYPE_CHECKING:
    from tests.layers_repo import LayersRepo


def _paths() -> list[list[str]]:
    """Return every public command path: each noun, each verb, and the top level."""
    root = typer.main.get_group(app)
    paths: list[list[str]] = []
    for name, command in root.commands.items():
        paths.append([name])
        verbs = getattr(command, "commands", {})
        paths.extend([name, verb] for verb in verbs)
    return paths


PATHS = _paths()


def test_every_gate_is_a_noun_with_verbs() -> None:
    nouns = {path[0] for path in PATHS if len(path) == 2}
    assert nouns == set(GATES)


@pytest.mark.parametrize("path", PATHS, ids=" ".join)
@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help_at_every_command_path_exits_0(
    path: list[str], flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([*path, flag]) == 0
    captured = capsys.readouterr()
    assert f"Usage: oo-ratchet {' '.join(path)}" in captured.out
    assert captured.err == ""


@pytest.mark.parametrize("noun", GATES)
def test_a_noun_without_a_verb_is_a_usage_error(
    noun: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A gate named without its verb never runs, so it must never pass."""
    assert main([noun]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"oo-ratchet: error: {noun} needs a command: " in captured.err


@pytest.mark.parametrize(
    "argv",
    [["oo"], ["oo", "--check", "src"], ["layers", "update", "--base-ref", "x"]],
    ids=" ".join,
)
def test_a_usage_error_prints_only_its_error_on_stderr(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """The usage event of a refused command line stays in the diagnostic log."""
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "oo-ratchet: error: " in err
    assert "[WARNING]" not in err


@pytest.mark.parametrize("noun", GATES)
def test_a_noun_without_a_verb_under_json_is_one_error_object(
    noun: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--json", noun]) == 2
    body = json.loads(capsys.readouterr().out)
    assert list(body) == ["error"]
    assert body["error"].startswith(f"{noun} needs a command: ")


def test_json_before_the_noun_and_after_the_verb_print_the_same_value(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    capsys.readouterr()
    code = main(["--json", "oo", "show", "src/app"])
    before = capsys.readouterr().out
    assert main(["oo", "show", "src/app", "--json"]) == code
    after = capsys.readouterr().out
    assert before == after
    assert "per_file" in json.loads(before)


@pytest.mark.parametrize("flag", ["--json", "-q", "--verbose"])
def test_a_global_flag_between_noun_and_verb_is_a_usage_error_saying_where_it_goes(
    flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["oo", flag, "show"]) == 2
    err = capsys.readouterr().err
    assert f"No such option: {flag}" in err
    assert f"{flag} goes before the noun or after the verb" in err


def test_an_unknown_option_gets_no_global_flag_hint(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["oo", "show", "--bogus"]) == 2
    assert "goes before the noun" not in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [
        ["-v", "-q", "oo", "show", "src/app"],
        ["-v", "oo", "show", "src/app", "-q"],
        ["oo", "show", "src/app", "--verbose", "--quiet"],
    ],
    ids=["root", "split", "leaf"],
)
def test_verbose_and_quiet_together_are_a_usage_error(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--verbose and --quiet cannot be used together" in captured.err


def test_verbose_echoes_the_diagnostic_log_to_stderr(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    capsys.readouterr()
    main(["-v", "oo", "show", "src/app"])
    assert "[INFO] oo_ratchet.cli_run: Running oo" in capsys.readouterr().err


def test_without_verbose_the_info_log_stays_off_stderr(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    capsys.readouterr()
    main(["oo", "show", "src/app"])
    assert "[INFO]" not in capsys.readouterr().err


@pytest.mark.parametrize("position", ["root", "leaf"])
def test_quiet_drops_warnings_but_keeps_the_error_line(
    position: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    command = ["design", "diff", "src/app", "--base-ref", "no-such-ref"]
    argv = ["-q", *command] if position == "root" else [*command, "-q"]
    capsys.readouterr()
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "[WARNING]" not in err
    assert "oo-ratchet design diff: error: " in err


def test_a_report_under_json_is_one_object_with_its_exit_code(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    capsys.readouterr()
    assert main(["suppressions", "update", "src/app", "--json"]) == 0
    body = json.loads(capsys.readouterr().out)
    assert body["command"] == "suppressions update"
    assert body["exit"] == 0
    assert isinstance(body["report"], list)
    assert body["report"]


def test_an_input_error_under_json_is_one_error_object(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    capsys.readouterr()
    assert main(["oo", "show", "nowhere", "--json"]) == 2
    captured = capsys.readouterr()
    body = json.loads(captured.out)
    assert list(body) == ["error"]
    assert "nowhere" in body["error"]
    assert "oo-ratchet oo show: error: " in captured.err
    assert "[WARNING]" not in captured.err


def test_a_usage_error_under_json_is_one_error_object(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["oo", "show", "--bogus", "--json"]) == 2
    captured = capsys.readouterr()
    body = json.loads(captured.out)
    assert list(body) == ["error"]
    assert body["error"].startswith("No such option: --bogus")
    assert "oo-ratchet: error: No such option: --bogus" in captured.err


@pytest.mark.parametrize("gate", ["oo", "coupling", "suppressions"])
def test_relax_refuses_a_blank_file(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    capsys.readouterr()
    argv = [gate, "relax", "src/app", "--file", " ", "--justify", "why"]
    assert main(argv) == 2
    assert "a blank path names no file" in capsys.readouterr().err


@pytest.mark.parametrize("gate", ["oo", "coupling"])
def test_rebaseline_refuses_a_blank_file(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    capsys.readouterr()
    argv = [gate, "rebaseline", "src/app", "--file", "", "--reason", "why"]
    assert main(argv) == 2
    assert "a blank path names no file" in capsys.readouterr().err


@pytest.mark.parametrize("gate", ["oo", "coupling", "suppressions"])
def test_rebaseline_refuses_a_blank_reason_as_an_input_error(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A blank reason is refused on stderr before any verdict, baseline or not."""
    del repo
    assert main([gate, "update", "src/app"]) in {0, 1}
    capsys.readouterr()
    assert main([gate, "rebaseline", "src/app", "--reason", " "]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    message = "rebaseline requires a non-blank --reason TEXT"
    assert f"oo-ratchet {gate} rebaseline: error: {message}" in captured.err


@pytest.mark.parametrize("gate", ["coupling", "suppressions"])
def test_relax_takes_the_base_whose_caps_it_compares_with(
    gate: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """``coupling relax`` reads the committed caps at ``--base-ref``."""
    del repo
    capsys.readouterr()
    argv = [gate, "relax", "src/app", "--file", "src/app/x.py", "--justify", "why"]
    main([*argv, "--base-ref", "HEAD"])
    assert "No such option" not in capsys.readouterr().err


def test_a_whole_tree_rebaseline_takes_the_base_whose_caps_it_reads(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """``--base-ref`` picks the committed caps, so a reset can name a usable base."""
    sha = repo.commit()
    capsys.readouterr()
    argv = ["coupling", "rebaseline", "src/app", "--reason", "why", "--base-ref", sha]
    assert main([*argv, "--require-base"]) == 0
    assert "Baseline reset" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("flags", "says"),
    [
        (["--base-ref", "nosuchref"], "FAIL: cannot resolve --base-ref nosuchref"),
        (["--require-base"], "FAIL: base ref unresolvable and --require-base is set"),
    ],
    ids=["bad-ref", "require-base"],
)
def test_a_whole_tree_rebaseline_fails_closed_on_a_base_it_cannot_resolve(
    flags: list[str], says: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A named ref that is not there, or no base under --require-base: exit 1."""
    repo.commit()
    capsys.readouterr()
    argv = ["coupling", "rebaseline", "src/app", "--reason", "why", *flags]
    assert main(argv) == 1
    assert says in capsys.readouterr().out
    assert not Path(".punt-labs/oo-ratchet/coupling-baseline.json").exists()


def test_relax_fails_closed_on_a_base_it_cannot_resolve(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A named ref that is not there gives no caps to compare with: nothing moves."""
    repo.commit()
    assert main(["coupling", "update", "src/app"]) == 0
    repo.edit("kernel", "import app.service\n\n\ndef a(): ...\n\n\ndef b(): ...\n")
    before = Path(".punt-labs/oo-ratchet/coupling-baseline.json").read_text()
    capsys.readouterr()
    argv = ["coupling", "relax", "src/app", "--file", "src/app/kernel.py"]
    assert main([*argv, "--justify", "why", "--base-ref", "nosuchref"]) == 1
    assert "FAIL: cannot resolve --base-ref nosuchref" in capsys.readouterr().out
    after = Path(".punt-labs/oo-ratchet/coupling-baseline.json").read_text()
    assert after == before


@pytest.mark.parametrize(
    "argv",
    [
        ["oo", "rebaseline", "src/app", "--reason", "--json"],
        ["coupling", "rebaseline", "src/app", "--reason", "-q"],
        ["oo", "relax", "src/app", "--file", "src/app/kernel.py", "--justify", "-v"],
        ["oo", "rebaseline", "src/app", "--reason", "--allow-ci-write"],
        ["coupling", "rebaseline", "src/app", "--reason", "--source", "PL-1"],
        ["coupling", "relax", "src/app", "--file", "a.py", "--justify", "--base-ref"],
        ["coupling", "rebaseline", "src/app", "--reason", "-hv"],
        ["coupling", "rebaseline", "src/app", "--reason", "r", "--source", "--json"],
        ["oo", "update", "src/app", "--source", "--require-base"],
    ],
    ids=[
        "reason-json",
        "reason-quiet",
        "justify-verbose",
        "reason-allow-ci-write",
        "reason-source",
        "justify-base-ref",
        "reason-short-flags",
        "source-json",
        "source-require-base",
    ],
)
def test_a_reason_that_is_a_global_flag_is_refused_before_anything_is_written(
    argv: list[str], repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty ``$REASON`` lets the next flag become the text; nothing is written.

    The caller meant that flag, so a ``--json`` it swallowed still gets its
    one ``{"error": ...}`` object.
    """
    del repo
    capsys.readouterr()
    assert main(argv) == 2
    captured = capsys.readouterr()
    says = "is an option, not its text: the text may not start with -- or be"
    assert says in captured.err
    if "--json" in argv:
        assert says in json.loads(captured.out)["error"]
    else:
        assert captured.out == ""
    assert not Path(".punt-labs/oo-ratchet/oo-audit.jsonl").exists()
    assert not Path(".punt-labs/oo-ratchet/coupling-audit.jsonl").exists()


def test_suppressions_log_prints_the_audit_history(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    assert main(["suppressions", "update", "src/app"]) == 0
    capsys.readouterr()
    assert main(["suppressions", "log", "src/app"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0].split() == ["Timestamp", "Total", "Verdict", "Reason"]
    assert lines[-1].split()[1:] == ["0", "update"]


def test_suppressions_log_names_the_file_a_relax_counted_not_a_total(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A relax entry counts one file, so its row names the file and its counts."""
    del repo
    entry = {
        "ts": "2026-01-01T00:00:00Z",
        "verdict": "relaxed",
        "file": "src/app/kernel.py",
        "before": 1,
        "after": 3,
        "reason": "vendor API",
        "commit": "abc1234",
    }
    audit = Path(".punt-labs/oo-ratchet/suppression-audit.jsonl")
    audit.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["suppressions", "log", "src/app"]) == 0
    row = capsys.readouterr().out.strip().splitlines()[-1]
    assert row.split()[1:3] == ["-", "relaxed"]
    assert row.endswith("src/app/kernel.py 1 -> 3: vendor API")


def _complete(words: str) -> list[str]:
    """Return the bash completions the installed entry point offers for ``words``."""
    env = {
        **os.environ,
        "_OO_RATCHET_COMPLETE": "complete_bash",
        "COMP_WORDS": words,
        "COMP_CWORD": str(len(words.split()) - 1),
    }
    done = subprocess.run(
        [sys.executable, "-m", "oo_ratchet"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.split()


def test_completion_offers_the_nouns() -> None:
    assert "layers" in _complete("oo-ratchet la")


def test_completion_offers_a_nouns_verbs() -> None:
    offered = _complete("oo-ratchet layers s")
    assert {"show", "suggest"} <= set(offered)


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (
            [
                "oo",
                "rebaseline",
                "src/app",
                "--file",
                "src/app/kernel.py",
                "--reason",
                " ",
            ],
            "rebaseline --file requires a non-blank --reason TEXT",
        ),
        (
            ["oo", "show", "src/app", "--namespace", "nosuchns"],
            "nosuchns",
        ),
    ],
    ids=["blank-reason", "bad-namespace"],
)
def test_a_value_refused_while_the_verb_runs_is_an_input_error_not_a_crash(
    argv: list[str], says: str, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    del repo
    capsys.readouterr()
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert says in err
    assert "Traceback" not in err
    assert "[ERROR]" not in err


def _crash(error: BaseException) -> Callable[..., NoReturn]:
    def run(*_args: object) -> NoReturn:
        raise error

    return run


@pytest.mark.parametrize(
    ("error", "says"),
    [
        (RuntimeError("boom"), "failed unexpectedly: RuntimeError: boom"),
        (KeyError(), "failed unexpectedly: KeyError"),
        (typer.Exit(0), "failed unexpectedly: Exit: 0"),
    ],
    ids=["message", "no-message", "stray-exit-0"],
)
def test_a_crash_is_no_verdict_with_one_error_line_and_one_error_object(
    error: Exception,
    says: str,
    repo: LayersRepo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A gate that crashed reached no verdict: exit 2, never 1 or 0."""
    del repo
    monkeypatch.setattr(OoGate, "run", _crash(error))
    capsys.readouterr()
    assert main(["oo", "show", "src/app", "--json"]) == 2
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"error": says}
    assert f"oo-ratchet oo show: error: {says}\n" in captured.err
    assert "Finished oo gate: error" in captured.err
    assert "Traceback" not in captured.err


def test_a_crash_while_telemetry_starts_is_no_verdict(
    repo: LayersRepo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A deleted working directory fails before the verb: still exit 2, never 1."""
    del repo

    def gone(_root: object) -> NoReturn:
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(cli_run, "TelemetrySettings", gone)
    capsys.readouterr()
    assert main(["oo", "show", "src/app", "--json"]) == 2
    captured = capsys.readouterr()
    says = "failed unexpectedly: FileNotFoundError: [Errno 2] No such file or directory"
    assert json.loads(captured.out) == {"error": says}
    assert f"oo-ratchet oo show: error: {says}\n" in captured.err
    assert "Traceback" not in captured.err


def test_an_interrupt_exits_130(
    repo: LayersRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    del repo
    monkeypatch.setattr(OoGate, "run", _crash(KeyboardInterrupt()))
    assert main(["oo", "show", "src/app"]) == 130
