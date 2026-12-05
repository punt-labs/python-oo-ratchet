# Goal mode: product brief

Status: the product definition PL-1791 started from, kept as a record. Goal mode
is built; its design record is `docs/architecture/goal-mode-design.md`, and
`docs/CONFIGURING.md` says how to use it. "Today" below means before the build.

## The problem

Today every check in `oo-ratchet` answers one question: did this change make
the code worse? A check like that is a guard. An agent, or a person, can pass
it by changing nothing, so it never tells anyone what to work on, how far from
done they are, or when to stop.

Teams that use coding agents want to hand an agent a goal such as "make this
package follow our architecture" and have it work until the goal is met. The
tool measures the code better than any agent can, so it should be the thing
that defines the goal, reports progress and says what to do next.

## Who it is for

- **A developer or team lead** who wants to set a target state for a package
  and see how far away it is.
- **A coding agent** that is told to reach that target and needs an exact
  answer to "am I done, and what next".
- **An adopter repository** (vox, quarry, lux, z-spec today) that already uses
  the existing checks and wants a path from "no regressions" to "done".

## What the user gets

1. **A stated target.** The repository says what "done" means in its own
   configuration. Done is a state of the code, not a feeling.
2. **A distance.** One command says whether the target is met, and if not, how
   far away it is, broken down by check.
3. **A next step.** The same command names the next piece of work, with the
   reason, so an agent does not have to choose among hundreds of findings.
4. **A way to start pursuing.** A slash command puts a coding agent into
   goal-pursuit mode: work the next step, check, repeat until the target is met,
   asking a person only at a real design fork.
5. **Optional help choosing the change.** A repository can switch on an
   LLM-backed helper that proposes the change for a step. It is off by
   default. Its proposals are accepted only if the existing checks confirm the
   code got closer to the target and nothing got worse.

## Every check can advise or enforce

This is a rule for the whole product, goal mode included. Each check, existing
or new, runs in one of two modes that the repository chooses:

- **Advise:** report what it finds and never fail the build.
- **Enforce:** fail the build when the check is not satisfied.

A repository can start every check in advise mode and move checks to enforce
mode one at a time. Goal mode follows the same rule: advise reports the
distance, enforce fails until the target is met.

## What success looks like

- An agent given only the goal command and a target can reach the target on
  this repository without a person choosing the work.
- This repository reaches its own target first and is the worked example.
- An adopter can turn on goal mode in advise mode without changing any state
  file or existing check result.

## Not in this brief

- How distance is computed, how steps are grouped or ranked, how the LLM helper
  is called and verified, and how the target is written in configuration. All of
  that is technical design and goes through a design mission.

## Decided by Jim (2026-11-28)

- The first LLM provider is OpenAI.
- The design mission should look at `langlearn-anki` and `cryptd` for existing
  provider abstractions. Findings so far, as input to that mission: `cryptd`
  has an OpenAI-compatible chat client in Go (`internal/inference/client.go`:
  messages, options, API key, timeout), so it shows the shape but is not
  reusable from Python. No DSPy usage was found in the working trees of
  `langlearn`, `langlearn-anki` or `langlearn-types`; where DSPy is used still
  needs to be confirmed.

## Open product questions

- Should enforce mode for goal be available per target, so a repository can
  enforce "no layer violations" while only advising on the rest?
- What is the first target a repository would pick? This repository's is
  "every layer, IO and design check at zero".
