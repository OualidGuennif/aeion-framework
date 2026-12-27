---
type: Component
title: "Spec change approval"
description: "tools/framework/spec-change classifies a specification delta as ordinary, core or invalid so agents know whether the owner must approve it."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/framework/spec-change
    title: "The classifier"
  - resource: ../../tools/framework/tests/test_spec_change.py
    title: "Its regression tests"
---

# Spec change approval

## Intent

Decide mechanically whether a change to an AxiomSpec touches a core rule (critical risk or weight above 75, in either base or head) and therefore requires the owner, or is ordinary and may be approved by an agent.

## Data sources

| Source | What is read | Owner | Freshness |
| --- | --- | --- | --- |
| `--base` | base specification, or `-` for a first version | caller | each run |
| `--head`, `--lock` | changed specification and its lock | author | each run |
| `--import`, `--files`, `--before`, `--after` | imported specs, changed paths, test file states | caller | each run |

## Inputs

```bash
python3 tools/framework/spec-change --base BASE.json --head HEAD.json --lock LOCK.json --json
```

It uses only the Python standard library and reads only the files named on its command line.

## Outputs

- Exit 0: ordinary change or no change; agents may approve.
- Exit 10: core rule touched; owner approval required.
- Exit 20: invalid change; nobody may approve as written.
- JSON output lists reasons, changed rules, and reviewer lists for tests, rules and parts.

## Invariants

1. A rule is core if it is critical or over the high band in the base or the head.
2. A core rule's test changes never pass as ordinary.
3. Unreadable, malformed or ambiguous input is invalid, never ordinary.

## Determinism

Same input files always produce the same verdict and lists.

## Acceptance checks

- `python3 tools/framework/tests/test_spec_change.py`

## Out of scope

- Editing the specification for the author.
- Replacing human review of changed test wording.
