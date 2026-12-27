---
type: Policy
title: "How code is written here"
description: "Small fitting changes in three passes, top-to-bottom readable code, honest comments, repository health caps and the review flow."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/git-hooks/pre-push
    title: "Review gate for team flow pushes"
  - resource: ../../tools/repo-health/repo-health
    title: "Structural scorecard and caps"
  - resource: ../../tools/release/release
    title: "The project's own release tool"
  - resource: ../../AGENTS.md
    title: "Repository rules"
---

# How code is written here

## Three passes

1. **Make it work.** The smallest edit that solves the problem; settle data shapes before logic; write a failing test first when practical.
2. **Make it right.** Fix the root cause, keep invalid states unrepresentable, and pin existing behaviour before restructuring.
3. **Follow practice.** Apply the project's naming, tests, docs, review and release rules; keep the diff focused.

When two attempted fixes share a failing premise, revisit the premise instead of adding a third fix. In an existing system the smallest fitting change wins; a larger redesign needs a concrete gain and the owner's yes.

## Transitions and coherence

- Finish one migration before starting another; remove the old path when its replacement lands.
- Subtract dead paths and stale flags before adding abstractions.
- Prefer standard tools and readable code over bespoke layers.
- Make retryable operations idempotent and give shared mutable state one owner.

## Code reads top to bottom

Write steps in order, each with a one-line comment stating intent for a non-obvious step. Avoid single-use helpers, one-implementation interfaces, speculative parameters and "Manager/Factory/Helper" layers without two real users.

## Comments

| Where | At most | What it says |
| --- | --- | --- |
| File or class header | 10 lines | purpose, authority boundary, `Spec: knowledge/<doc>.md` |
| Public method | 6 lines | contract: inputs, output, refusals |
| Inside a function | 1 line per step | the why or the trap |

Never put dates, ticket numbers, bug history or TODO lists in comments; the commit message holds history.

## Repository health

`python3 tools/repo-health/repo-health` fails when `AGENTS.md` exceeds 120 lines, `work/current.md` exceeds 150, a source file exceeds 1,500 lines, a comment block exceeds 20 lines, or there are more than nine top-level folders. It warns at 600-line source files, folders with more than 25 source files, missing `apps/<name>`/`packages/<name>` READMEs and unfilled handovers. `work/` is local and ignored by git.

## Branch, review and release

- Small commits with short English messages; `CHANGELOG.md` gets a line under `## [Unreleased]`. Conventional Commit titles choose the bump: `feat` minor, `!` major, otherwise patch.
- Local mode is the default; the owner pushes. Team mode (`git config aeion.mode team`) works on `develop`: before pushing, skill `pr-review` records `Review: OK` for the exact commit in `.aeion/reviews/<sha>.md`. `tools/git-hooks/pre-push` refuses `develop` without it and direct pushes to `main`.
- Enable the hooks with `git config core.hooksPath tools/git-hooks`; pre-commit runs `knowledge-check`, `doc-links` and `repo-health`.
- Releases use the project's own `tools/release/release`: it bumps `VERSION`, dates the `CHANGELOG.md` section and prints the release PR body or `--notes VERSION`. `VERSION` is never edited by hand.
- A sensitive diff gets a security review; an interface diff needs rendered evidence before shipping.
