# Design Decisions

The decision log of `oo-ratchet`. Each decision is an ethos ADR record in
`.punt-labs/ethos/adrs/`, which holds its context, decision, consequences and
rejected alternatives; this file indexes them so a topic search finds them
(`grep -in '^## DES-.*<topic>' DESIGN.md`). Read the record before proposing
a change on its topic. `tests/test_docs_structure.py` fails when an ADR record
and its entry here disagree.

## DES-001: Goal mode: one opinion, pursued by an agent

**Status:** settled. **Record:** [`.punt-labs/ethos/adrs/DES-001.yaml`](.punt-labs/ethos/adrs/DES-001.yaml)

## DES-002: Command spelling: noun then verb, no aliases; --shadow-check becomes --base-ref

**Status:** settled. **Record:** [`.punt-labs/ethos/adrs/DES-002.yaml`](.punt-labs/ethos/adrs/DES-002.yaml)

## DES-003: The advisor: an optional model that plans and does not code

**Status:** settled. **Record:** [`.punt-labs/ethos/adrs/DES-003.yaml`](.punt-labs/ethos/adrs/DES-003.yaml)

## DES-004: OpenAI SDK used directly behind narrow ports; DSPy not used

**Status:** settled. **Record:** [`.punt-labs/ethos/adrs/DES-004.yaml`](.punt-labs/ethos/adrs/DES-004.yaml)

## DES-005: OpenAI Decisions API as a second narrow port (Judge)

**Status:** settled. **Record:** [`.punt-labs/ethos/adrs/DES-005.yaml`](.punt-labs/ethos/adrs/DES-005.yaml)

## DES-006: Delivery as the /oo-ratchet:improve plugin command, with a tool-printed guide

**Status:** settled. **Record:** [`.punt-labs/ethos/adrs/DES-006.yaml`](.punt-labs/ethos/adrs/DES-006.yaml)

## DES-007: No security restriction is added to the product without the product manager's approval

**Status:** settled. **Record:** [`.punt-labs/ethos/adrs/DES-007.yaml`](.punt-labs/ethos/adrs/DES-007.yaml)

## DES-008: The oo-ratchet command line is a noun-verb tree: one verb is one action

**Status:** settled. **Record:** [`.punt-labs/ethos/adrs/DES-008.yaml`](.punt-labs/ethos/adrs/DES-008.yaml)
