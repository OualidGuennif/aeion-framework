---
type: Policy
title: "Specs first, and links to code"
description: "Component specs in the eight OKF sections, two-way links between docs and code, decisions, and framework mode with the project specification."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/knowledge/doc-links
    title: "The two-way link checker"
  - resource: ../../tools/knowledge/knowledge-check
    title: "The knowledge format check"
---

# Specs first

The spec is the source of truth; the code implements it. A component doc carries these eight sections in order:

```markdown
## Intent              one or two sentences: what it is for
## Data sources        | Source | What is read | Owner | Freshness |
## Inputs              exact structure, fields, units, allowed values
## Outputs             exact structure plus every refusal and error code
## Invariants          numbered; each names the test that proves it
## Determinism         deterministic | bounded | adaptive, and why
## Acceptance checks   commands that pass or fail
## Out of scope        what it does not do, one line each
```

A component with screens adds `## Interface` before the code: screens, navigation on phone and desktop, empty/loading/error states, shared blocks and the pages read ([UI and UX](ui-ux.md)).

## Where the spec lives

- Component documents live in `knowledge/components/` and are indexed there; `knowledge/index.md` is the root entry point.
- A behaviour change starts in the owning doc, then a test, then code. An internal change that alters no documented fact says so with a `Docs-Checked: knowledge/<doc>.md -- <why>` commit trailer.
- A durable choice with more than one defensible answer belongs in `knowledge/decisions/` when a decision record is needed.
- Framework mode is on when `axiom.lock.json` at the root (or in `spec/` or `knowledge/spec/`) vouches for the specification, or when the owner connects an aeion-framework service. This repository's lock points at `spec/aeion-framework.spec.json` (`PROJECT-010`). Component docs explain how the code meets the requirements; code names them with `@req`. Disagreements go to `axiom-proposals.md` ([framework mode](../components/framework-mode.md), [spec change](../components/spec-change.md)).

## Links between docs and code

- **Frontmatter:** every concept has `type`, `title`, `description`, `status`; `description` is at most 250 characters. A volatile doc may add `review_after: YYYY-MM-DD`; `tools/knowledge/stale` fails after that date.
- **Doc to code:** `sources` lists files or folders with `resource: ../../path`. A folder source covers its files for the doc gate.
- **Code to doc:** a described file carries `Spec: knowledge/<doc>.md` in its leading header, and that doc lists the file or a folder holding it.
- `tools/knowledge/doc-links` fails on a missing source, a dangling `Spec:` line, or an L4 mismatch (a file names a doc that omits it). With `--diff BASE` it also requires a covering doc to change or a `Docs-Checked` trailer.
- `tools/knowledge/knowledge-check` enforces frontmatter, stable-doc indexes, component sections, body length and links.
- A nested project with its own `AGENTS.md` and `knowledge/index.md` owns its `Spec:` pointers.
- Header discovery reads bounded leading comments/docstrings in text files, never follows symlinks, and skips Markdown, `knowledge/`, dependency/cache folders and secret paths.

## What reviewers verify

- The component doc has all eight sections and names a test for each invariant.
- `@req` IDs added or kept match the code beside them.
- `python3 tools/knowledge/knowledge-check` and `python3 tools/knowledge/doc-links` pass.
