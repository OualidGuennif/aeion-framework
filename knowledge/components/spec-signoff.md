---
type: Component
title: "Spec sign-off"
description: "tools/framework/spec-signoff reports which rules of the committed specification a change touches and whether their bound tests passed on this tree."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/framework/spec-signoff
    title: "The sign-off check"
  - resource: ../../tools/framework/tests/test_spec_signoff.py
    title: "Its regression tests"
  - resource: ../../tools/framework/spec-change
    title: "Approval classifier used beside it"
  - resource: ../../axiom.lock.json
    title: "The repository lock"
  - resource: ../../spec/aeion-framework.spec.json
    title: "The repository self-specification"
---

# Spec sign-off

## Intent

Before finishing a change, show which requirements of the repository's own AxiomSpec it touches, whether each bound test ran and passed on the current tree, and whether only the owner may approve a changed rule.

## Data sources

| Source | What is read | Owner | Freshness |
| --- | --- | --- | --- |
| `axiom.lock.json` and the file at its `spec_path` | rules, tests, bindings and bands | repository | each run |
| git | changed files since the base | repository | each run |
| JUnit XML reports or the configured report folder | test file, symbol and result | caller/CI | newer than changed files |

This repository's lock names `spec/aeion-framework.spec.json` at the root.

## Inputs

```bash
tools/framework/spec-signoff --diff origin/main --worktree --report REPORT_OR_FOLDER
tools/framework/spec-signoff record .aeion/test-reports/test.xml server/tests/test_service.py -- python3 server/tests/test_service.py -v
```

`--allow-planned` keeps planned tests as unknown without failing. `--json` prints one document. `--import` supplies an imported specification not stored locally.

## Outputs

- Exit 0: no spec, no touched rule, or all touched active rules proven.
- Exit 1: stop; a touched rule is unproven or a check failed.
- Exit 2: bad arguments.
- Exit 3: a touched rule's result is unknown, never counted as passed.
- It also names who approves a rule change according to `spec-change`.

## Invariants

1. A rule counts as touched when the specification, its bindings or an `@req` annotation in a changed file names it.
2. A test result counts only when the report names that file and is newer than the changed files.
3. Missing or unreadable reports never count as pass.

## Determinism

The verdict depends on git state, the locked specification and report files; no model is used.

## Acceptance checks

- `python3 tools/framework/tests/test_spec_signoff.py`
- `python3 tools/framework/tests/test_spec_change.py`

## Out of scope

- Creating or editing tests for the author.
- Proving an unrun or skipped test.
