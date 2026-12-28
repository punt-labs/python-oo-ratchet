---
type: "Reference"
title: "The goal advisor"
description: "How goal propose asks a language model for a plan: the two flows, the OpenAI adapter, checks on the reply and consent rules."
tags: [goal, advisor, llm]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T21:56:10.703Z
sources:
  - id: openwiki-source-43b6dd85113798e83cc299c0
    resource: repo://docs/CONFIGURING.md
  - id: openwiki-source-6a9b8db214d2d49530cdc118
    resource: repo://src/oo_ratchet/core/adapters/openaitext.py
  - id: openwiki-source-5b5a5d92faf4c46319445aa6
    resource: repo://src/oo_ratchet/core/adapters/refusaltext.py
  - id: openwiki-source-5b2d47d03157214643d3b9c3
    resource: repo://src/oo_ratchet/core/adapters/scannedfiles.py
  - id: openwiki-source-b45ebc73b158dd9b4093f3bc
    resource: repo://src/oo_ratchet/core/adapters/smellsession.py
  - id: openwiki-source-a3088d239a6c87530e5dfc71
    resource: repo://src/oo_ratchet/core/application/modelplanner.py
  - id: openwiki-source-c88742516914338dce55608b
    resource: repo://src/oo_ratchet/core/application/nextsteps.py
  - id: openwiki-source-58b9c2f5b27909287919a83c
    resource: repo://src/oo_ratchet/core/application/proposals.py
  - id: openwiki-source-eb4e28310f5ab24edeae1b4f
    resource: repo://src/oo_ratchet/core/application/smellreview.py
  - id: openwiki-source-d6a5a0a24bc28561f1851c9c
    resource: repo://src/oo_ratchet/core/application/survey.py
  - id: openwiki-source-3efd91f17b13de4528c978a4
    resource: repo://src/oo_ratchet/core/domain/llmspec.py
  - id: openwiki-source-2745663d14b318ab6e1a881b
    resource: repo://src/oo_ratchet/core/domain/planlimits.py
  - id: openwiki-source-a66af7b1724ea079c2588279
    resource: repo://src/oo_ratchet/core/domain/smell_shortlist.py
  - id: openwiki-source-dbb79dd4dabdaa01d8c9423b
    resource: repo://src/oo_ratchet/goal/cli.py
  - id: openwiki-source-e84fac68affcf3f0f4209dbb
    resource: repo://src/oo_ratchet/goal/flows.py
  - id: openwiki-source-2836eef769adb5902d7ebe70
    resource: repo://src/oo_ratchet/goal/nextflow.py
  - id: openwiki-source-71e7ef8de225540a04ed08d4
    resource: repo://src/oo_ratchet/goal/proposerun.py
  - id: openwiki-source-e9ec71ef6555bba8611ce62f
    resource: repo://src/oo_ratchet/goal/suppressed.py
generated: { by: "claude-code", at: "2026-12-28T21:56:10.703Z" }
---

# The goal advisor

`oo-ratchet goal propose <src>` asks a language model what to do next. It is the only command that can send source code to a model, and it writes no file. This page covers the flows, the smell review, the ports and adapter, the checks on the model's reply, the consent rules and the tests.

Related pages: [Goal mode](goal-mode.md), [The design check](../gates/design.md). The user-facing description is in `docs/CONFIGURING.md`, section "Goal Advisor: `goal propose`".

## The flows

`flow_for` (`goal/flows.py`) picks the flow from the command line:

- **No `--cause`: `NextFlow`.** The whole-goal flow. It asks the model for the next step, or at most three, from every finding, then plans those steps.
- **`--cause ID`: `ProposeFlow`.** The one-cause flow. A single request plans that cause.
- **`--shortlist`: the shortlist flow.** It prints the places the smell review would ask about and why each was picked. It needs no key and sends nothing, and it takes no `--cause` and no `--dry-run-prompt`.

The whole-goal flow also runs the smell review (below) as a further request when anything is shortlisted.

The command is `oo-ratchet goal propose [SRC ...] [--cause ID] [--dry-run-prompt] [--shortlist] [--json]`. The `propose` verb and its `--cause`, `--dry-run-prompt` and `--shortlist` options are declared in `goal/cli.py`; the verb runs `GoalProposeRun` (`goal/proposerun.py`) through `GoalVerb`. `GoalProposeRun` turns every refusal into a `GoalInputError`, which `GoalVerb` reports as one stderr line (and `{"error": ...}` under `--json`) with exit 2, before any network use. See [The noun-verb command tree](../architecture/command-tree.md).

### Whole-goal flow: two requests

1. **The survey.** `Survey` (`core/application/survey.py`) ranks every cause and builds a prompt from the standings of all checks. Its `FRAMING` text says: every problem the static analysis found, including those within a check's allowance, grouped by cause; tier 0 is layer and size problems, tier 1 design smells, tier 2 file metrics and suppressions; choose the next step or at most `MOST_STEPS` (3) steps, from the large structure down to the details, and do not plan beyond them. Each line lists a cause with its tier, size, modules (with their rings) and problem, plus each check's gap count, allowance and whether it is enforced. It carries no source code. A per-file ignore named in `[tool.oo-ratchet.goal.suppressions.accept]` is not a gap, so it is never offered as a fix. When the prompt would exceed `max-prompt-bytes`, the least important causes are left out and the count is stated; if even the framing alone is over, it raises `PlanRefusedError`.
2. **The plan.** `NextSteps` (`core/application/nextsteps.py`) reads the first reply. The reply must be an object with exactly one key, `steps`, holding between one and three steps; each step has exactly `causes` (at least one string), `why` (a string) and `read` (a list of strings). A cause id that was not offered raises `ModelError("bad_reply")`. A file to read is kept only if it matches a plain relative path pattern and has no `..`, and at most eight (`MOST_READS`) are kept. The chosen causes' gaps, plus a `read-first` context gap for each kept path, become one combined cause, and `ModelPlanner` plans it with the source of the modules involved. The first reply's `why` texts are added to the advice.

The plan is not comprehensive. The agent makes the change, the gauges measure it, and the next run asks again.

### One-cause flow

`ModelPlanner` (`core/application/modelplanner.py`) builds a prompt for the cause: its gaps (rule, module, symbol, detail), the remedy advice, the ring of each module, and file excerpts, then asks the model. The source files are read with the room the prompt has left; it searches for the largest file cap whose serialized prompt fits `max-prompt-bytes`. If the prompt without any file text is already over the limit, it raises `PlanRefusedError` before any call.

Every string that comes from the repository is placed in a one-line JSON value and labelled untrusted data, never instructions (`UNTRUSTED` in `modelplanner.py` and `survey.py`; `promptdata.py` writes the lines). Lone surrogates are replaced and the line-break characters NEL, LINE SEPARATOR and PARAGRAPH SEPARATOR are escaped so no string can end its line.

## The smell review

Three of Fowler's smells need a reader's judgement, so no design rule reports them. The whole-goal flow shortlists places from the syntax and asks the model about those places only, in one further request.

| Smell | Shortlisted by | Most |
| --- | --- | --- |
| Mysterious Name | `core/domain/mysterious_names.py`: a name such as `data`, `info`, `tmp` or `obj`, or a one- or two-letter variable or parameter bound outside a loop, conventional names left out | 15 |
| Comments | `core/domain/explaining_comments.py`: inside a function body, a comment of three or more lines, or one followed by five or more lines of code | 10 |
| Alternative Classes with Different Interfaces | `core/domain/alternative_classes.py`: two classes one union accepts, or one function returns, each with a public method the other lacks | 5 |

How it runs:

- `shortlist` (`core/domain/smell_shortlist.py`) takes the candidates of each smell in turn, clearest first within each. `smell_candidates` (`core/adapters/smellsession.py`) leaves out a file outside the project root, a file the `exclude` globs hide, and a file that does not parse (one warning line each).
- A place the repository has reviewed and left, recorded in the `reviewed` list of `[tool.oo-ratchet.goal.design-advisory]` under the smell's name, is left out and the next place moves up.
- `SmellReview` (`core/application/smellreview.py`) builds one request. When the places do not fit in `max-prompt-bytes`, the last are left out and the output counts them; when not even the first fits, the review is refused.
- The model names a place by its number only, so the smell, the symbol and the file in a finding always come from the scan, never from the reply. An unknown number or an empty reason is `bad_reply`. Only an unparseable reply is asked again, up to `attempts`.
- `SmellSession` runs after the proposal session's `permit`, so the same two consents apply. `--dry-run-prompt` prints the smell request after the first plan request.
- The output (`core/adapters/smellview.py`) gives, for each smell, the symbol with its file and line, the reason and one concrete change. Under `--json` the result gains a `smells` object. The exit code is 1 when either the plan or the smell review got no answer.

## The reply and the predicted impact

The plan reply is one JSON object. `REPLY_SHAPE` in `core/application/modelplanner.py` asks for `steps` (each with `file`, a repo-relative path of one file and never a directory, `change` and `why`) and a `summary`. The summary is asked to be one sentence on what the steps do, then `Predicted impact on the score:` followed by the model's guess at which problems the steps clear and how the tier counts should move, marked as a prediction, not a measurement. Nothing checks that prediction, and `PlanLimits` only refuses control characters in the summary. `read_plan` in `core/application/planreply.py` parses the reply into a `Plan`.

## Checks on the plan

`PlanLimits` (`core/domain/planlimits.py`) enforces what a plan may hold. Every violation is a `PlanRejectedError` whose reason is a fixed token that never carries a path or reply text:

- No steps (`no-steps`), more than `max_steps` steps (`too-many-steps`), or a blank file, change or reason (`empty-step`).
- Any control, format, surrogate or line-break character in a summary or step (`control-character`).
- The same change to the same file twice (`duplicate-step`); names are Unicode-folded and trailing dots and spaces are dropped, as Windows resolves them.
- A path that is not a plain relative path inside the repository, such as one with `..`, a backslash, a NUL, a drive-style colon in its first part, a trailing slash or an empty part (`outside-repo`, outcome `rejected-path`).

A plan may name any other file in the repository, `pyproject.toml` and `Makefile` included: no file is protected. When a plan is refused for its path, the output says the path was not a plain repo-relative file path, that the reply was refused whole, and that `oo-ratchet goal show --next 3` lists the ranked fixes without the advisor (`core/adapters/refusaltext.py`). The path itself is never shown.

`Proposals` (`core/application/proposals.py`) runs the loop. It retries only an unparseable reply (`bad_reply`) while `attempts` remain. A plan that breaks a limit, a model error and a refused path are not retried. It returns a `Proposal` whose outcome is `planned`, `rejected-path`, `rejected-reply` or `model-error`. A failing event sink never changes the result.

## Ports and the OpenAI adapter

The advisor needs two things from outside, defined as protocols in `core/application/modelports.py`: `TextModel.complete(prompt) -> str` and `SourceFiles.read(paths, max_bytes)`. `ScannedFiles` (`core/adapters/scannedfiles.py`) finds each requested module among the files the scanner keyed by that module, so a namespace selection maps correctly, and delegates the reading to an inner `SourceFiles`. When the scan found no files it reads nothing. The inner reader, `RootedSourceFiles` (`core/adapters/sourcefiles.py`), applies the `exclude` globs and the byte cap and reports how many files were excluded.

`OpenAiText` (`core/adapters/openaitext.py`) implements `TextModel` over the OpenAI SDK's Responses API:

- Every request sets `store: false`.
- The key is read once at construction from the environment variable named by `api-key-env` (default `OPENAI_API_KEY`), held in a masked wrapper, and never logged or put in an error. An unset key raises `ModelError("api_key_unset")`.
- The base URL comes from `OO_RATCHET_LLM_BASE_URL`, not from a repository file, and must be https or http to a loopback host; the default is `https://api.openai.com/v1`. Otherwise `base_url_refused`.
- The SDK client is built without the environment, ignores proxy variables and does not retry.
- The model resolves from the config, then `OO_RATCHET_MODEL`, then the `high` tier. The tiers `low`, `medium` and `high` map to `gpt-6.1-terra`, `gpt-6.2-sol` and `gpt-6.2-astra`.
- `effort` is sent as `reasoning.effort`. The adapter never sends `temperature`. JSON mode is sent only when the settings and the model profile allow it, and the prompt must mention JSON.
- Failures become a `ModelError` holding only a short token and, for HTTP errors, the status code. A reply that is empty, not valid UTF-8 or larger than `max-reply-bytes` is also a `ModelError`.

## Settings and consent

The settings live in `[tool.oo-ratchet.goal.llm]` and are parsed by `LlmSpec` (`core/domain/llmspec.py`). Every key has a default: `enabled` true, `model` and `effort` unset, `api-key-env` `OPENAI_API_KEY`, `timeout-seconds` 60, `max-prompt-bytes` 60000, `max-reply-bytes` 1048576, `max-steps` 12, `attempts` 2, plus an `exclude` glob list that a setting can only add to. Numeric keys have ceilings, and an unknown key is an error. There is no base URL setting on purpose.

Two consents are required: the key variable must be set, and the user must run the verb. `enabled = false` forbids it. Exit codes: 0 for a plan printed, nothing left to propose, a dry run or a shortlist; 1 for no usable smell answer or no usable plan (the call failed, the reply did not parse within `attempts`, or the plan was rejected); 2 for a refusal before any network use (unset key, `enabled = false`, a prompt over the limit, a bad `llm` key or an unknown cause). `--dry-run-prompt` prints the first request and the smell request and sends nothing.

## Telemetry

`Usage` (`usage.py`) provides a sink that records one `oo-ratchet.goal.proposal` event per plan asked for. It records the outcome, the provider, the wall time and the step count, and never a path, prompt, model name or reply.

## Tests

The tests run the real command and the real OpenAI SDK against a loopback server: `tests/goal/fake_openai.py` answers like the Responses API, and `tests/goal/test_next_steps.py` drives the whole-goal flow, including the unusable first-reply cases, the dry run and the predicted-impact line. `tests/goal/test_goal_smells.py` drives the smell review and `--shortlist` through the command. A live check against the real API is skipped unless `OO_RATCHET_LIVE=1` and a key are set (`tests/goal/test_openai_live.py`).
