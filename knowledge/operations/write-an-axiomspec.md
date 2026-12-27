---
type: Runbook
title: "Write and change an AxiomSpec"
description: "How this repository authors its self-specification and how an agent changes a rule when framework mode is on."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/framework/spec-change
    title: "Who approves a rule change"
  - resource: ../../tools/framework/spec-signoff
    title: "Rule touch and test proof check"
  - resource: ../../spec/aeion-framework.spec.json
    title: "The repository self-specification"
  - resource: ../../axiom.lock.json
    title: "Its lock"
---

# Write and change an AxiomSpec

The first version is the owner's to approve. Afterwards agents may change ordinary rules; core rules (risk `critical`, or weight above 75) need the owner's approval ([spec change](../components/spec-change.md)).

## The repository's own specification

This repository's self-specification is `spec/aeion-framework.spec.json` with `PROJECT-010` and version `1.1.11`, vouched for by root `axiom.lock.json`. Validate it with:

```bash
python3 AxiomSpec/axiom.py check spec/aeion-framework.spec.json
python3 tools/framework/spec-change --base BASE.json --head spec/aeion-framework.spec.json --lock axiom.lock.json
```

`spec/` and `axiom.lock.json` are part of the repository's contract; agents do not move or rewrite them as part of tooling adoption.

## Writing rules

- Keep rules few and observable: one obligation each, with a test that can fail. A rule the code does not hold today is a finding, not a wish.
- Give each rule its `title`, trigger/conditions, subject and response, weight 1-100 and risk; 76-100 is critical.
- Bind each rule to a test (`state: implemented` with a real file/symbol, or `planned` with where it will be) and to code via `@req` annotations or a Component boundary.
- Never include private names, addresses, tokens or personal details in a public specification.
- Write a lock beside the specification or at the root with `project_id`, `version`, `spec_path` and `spec_sha256` computed from the canonical JSON.

## Changing a rule

1. Raise `release.version`, set `release.previous`, and raise `revision` on each changed node; retire instead of reusing an ID.
2. Update the lock fingerprint and ask `tools/framework/spec-change` whether the change is ordinary, core or invalid.
3. Ordinary changes may be approved by an agent; a core change waits for the owner and is kept out of a mixed pull request.
4. New wording for a `must` rule or a retired rule needs a Decision and a `release.compatibility` entry.
5. Keep core-rule tests in place; moved, renamed or skipped core tests wait for the owner.
6. Run `python3 AxiomSpec/axiom.py check ...` and `tools/framework/spec-signoff --worktree` before sign-off.

## Acceptance checks

- `python3 tools/framework/tests/test_spec_change.py`
- `python3 tools/framework/tests/test_spec_signoff.py`
- `python3 AxiomSpec/axiom.py check spec/aeion-framework.spec.json`
