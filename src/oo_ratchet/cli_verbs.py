"""The ``oo-ratchet <noun> <verb>`` commands: their options and how each runs.

A verb declares the options it reads. Every verb also takes the source
(``SRC ...`` and ``--namespace``) and the global output flags (``--json``,
``-v``, ``-q``), which are accepted before the noun or after the verb.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING, Any, ClassVar, Self

import typer

from .cli_options import Opt, option
from .cli_run import Invocation, Output, Settings
from .gate_command import Build, GateCommand
from .gate_options import GateOptions

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink

__all__ = [
    "HELP_OPTIONS",
    "Call",
    "GateVerb",
    "GateVerbs",
    "Noun",
    "Opt",
    "Runner",
    "Values",
    "Verb",
    "option",
]

HELP_OPTIONS = {"help_option_names": ["-h", "--help"]}
"""Every command answers ``-h`` as it answers ``--help``."""

type Values = Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class Call:
    """One verb's run: its values, its output and the advisor's proposal sink."""

    values: Values
    output: Output
    sink: ProposalSink

    def options(self) -> GateOptions:
        """Return the gate options these values select.

        Raises:
            typer.BadParameter: the source selection is invalid.
        """
        try:
            src = GateOptions.select(
                self.values.get("src"), self.values.get("namespace")
            )
        except (ValueError, OSError) as exc:
            raise typer.BadParameter(str(exc)) from exc
        return GateOptions.of(src, self.values)


type Runner = Callable[[Call], int]


@dataclass(frozen=True, slots=True)
class Verb:
    """One verb of a noun: its name, help, options and what it runs."""

    name: str
    help: str
    options: tuple[inspect.Parameter, ...]
    run: Runner
    sourced: bool = True
    """Whether the verb takes the source operands; ``goal guide`` does not."""

    def signature(self) -> inspect.Signature:
        """Return the parameters Typer reads: the context, then every option."""
        source = Opt.SOURCE_OPTIONS if self.sourced else ()
        return inspect.Signature(
            [Opt.CONTEXT, *source, *self.options, *Opt.OUTPUT_OPTIONS]
        )


class GateVerb:
    """Run one gate operation: set its action field and run the gate."""

    _gate: str
    _action: str
    _build: Build
    _native: bool

    def __new__(
        cls, gate: str, action: str, build: Build, *, native: bool = False
    ) -> Self:
        """Run ``action`` (a ``GateOptions`` field, or "" for a view) of ``gate``.

        A ``native`` verb prints the gate's own JSON view under ``--json``.

        Raises:
            ValueError: ``action`` names no ``GateOptions`` field.
        """
        if action and action not in {f.name for f in fields(GateOptions)}:
            msg = f"{action!r} is not a gate option"
            raise ValueError(msg)
        self = super().__new__(cls)
        self._gate = gate
        self._action = action
        self._build = build
        self._native = native
        return self

    def __call__(self, call: Call) -> int:
        """Run the gate with the verb's values and return its exit code."""
        values = dict(call.values)
        if self._action:
            values[self._action] = True
        self._narrow(values)
        values["json"] = all((self._native, call.output.json))
        options = Call(values, call.output, call.sink).options()
        return GateCommand(self._gate, self._build).main(
            options, call.output, call.sink
        )

    @staticmethod
    def _narrow(values: dict[str, Any]) -> None:
        """Turn ``rebaseline --file`` into a reset of those files only.

        No ``--file`` resets the whole tree. Either reset needs a non-blank
        reason, which the audit entry records. Only the reset of named files
        compares with a base, so the whole tree refuses ``--base-ref`` and
        ``--require-base``.
        """
        if not values.get("files"):
            values["files"] = None
            GateVerb._reasoned(values)
            GateVerb._unbased(values)
            return
        values.pop("rebaseline", None)
        if not str(values.get("reason") or "").strip():
            msg = "rebaseline --file requires a non-blank --reason TEXT"
            raise typer.BadParameter(msg)

    @staticmethod
    def _reasoned(values: Mapping[str, Any]) -> None:
        """Refuse a whole-tree rebaseline given a blank ``--reason``."""
        if values.get("rebaseline") and not str(values.get("reason") or "").strip():
            msg = "rebaseline requires a non-blank --reason TEXT"
            raise typer.BadParameter(msg)

    @staticmethod
    def _unbased(values: Mapping[str, Any]) -> None:
        """Refuse a base on a whole-tree rebaseline, which reads none."""
        based = any((values.get("base_ref"), values.get("require_base")))
        if values.get("rebaseline") and based:
            msg = "--base-ref and --require-base apply only with --file"
            raise typer.BadParameter(msg)


class GateVerbs:
    """Make the verbs of one gate; each sets the action field its name selects."""

    ACTIONS: ClassVar[Mapping[str, str]] = {
        "show": "",
        "relax": "",
        "audit": "audit_completeness",
    }
    """A verb's action field where it is not the verb's name; ``""`` sets none."""

    _gate: str
    _build: Build

    def __new__(cls, gate: str, build: Build) -> Self:
        """Make verbs that run ``gate``, built by ``build``."""
        self = super().__new__(cls)
        self._gate = gate
        self._build = build
        return self

    def verb(
        self, name: str, text: str, options: tuple[inspect.Parameter, ...]
    ) -> Verb:
        """Return the verb ``name``; ``show`` prints the gate's own JSON view."""
        action = self.ACTIONS.get(name, name)
        run = GateVerb(self._gate, action, self._build, native=name == "show")
        return Verb(name, text, options, run)


class _MissingVerbError(typer.BadParameter):
    """A noun was given without one of its verbs: a usage error, exit 2."""

    def format_message(self) -> str:
        """Return the message as given, without the ``Invalid value`` prefix."""
        return self.message


class Noun:
    """One command noun: a Typer group of verbs; without a verb, a usage error."""

    _name: str
    _help: str
    _verbs: tuple[Verb, ...]

    def __new__(cls, name: str, text: str, verbs: tuple[Verb, ...]) -> Self:
        """Group ``verbs`` under ``name``; its usage events are named ``name``."""
        self = super().__new__(cls)
        self._name = name
        self._help = text
        self._verbs = verbs
        return self

    def app(self) -> typer.Typer:
        """Return the Typer group of this noun's verbs."""
        group = typer.Typer(
            name=self._name,
            help=self._help,
            context_settings=HELP_OPTIONS,
            invoke_without_command=True,
            add_completion=False,
        )
        group.callback()(self._bare)
        for verb in self._verbs:
            group.command(verb.name, help=verb.help)(self.handler(verb))
        return group

    def _bare(self, ctx: typer.Context) -> None:
        """Refuse this noun given without a verb: a usage error, exit 2.

        A gate named without its verb never runs, so it must never pass: a
        script whose verb went missing fails instead of reading as a pass.
        """
        if ctx.invoked_subcommand is None:
            verbs = ", ".join(verb.name for verb in self._verbs)
            raise _MissingVerbError(f"{self._name} needs a command: {verbs}")

    def handler(self, verb: Verb) -> Callable[..., None]:
        """Return the function Typer calls for ``verb``, with its parameters."""

        def handler(ctx: typer.Context, **values: Any) -> None:
            raise typer.Exit(self.run(ctx, verb, values))

        vars(handler)["__signature__"] = verb.signature()
        return handler

    def run(self, ctx: typer.Context, verb: Verb, values: Values) -> int:
        """Run ``verb`` with ``values`` and the root flags on ``ctx``."""
        settings = Settings.of(ctx).merged(values)
        output = Output(f"{self._name} {verb.name}".strip(), as_json=settings.json)
        invocation = Invocation(self._name, settings, output)
        return invocation.run(lambda sink: verb.run(Call(values, output, sink)))
