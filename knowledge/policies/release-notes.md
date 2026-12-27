---
type: Policy
title: "Release notes and changelog lines"
description: "How CHANGELOG.md lines are written and how the project's release tool cuts a version and prints its notes."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/release/release
    title: "The project's release tool"
  - resource: ../../CHANGELOG.md
    title: "The changelog"
  - resource: ../../AGENTS.md
    title: "Commit and version rules"
---

# Release notes and changelog lines

## A changelog line

- Every change adds a line under `## [Unreleased]` in `CHANGELOG.md`.
- Lines are short, user-visible statements; `- Added:`, `- Fixed:`, `- Improved:`, `- Docs:`, `- Tests:`, `- Chore:` and `- Package:` are used in this repository.
- Conventional Commit titles choose the next bump: `feat` is minor, `!` is major, anything else is patch.
- Do not mention internal tickets, private hosts, people, secrets or details that belong only in a commit message.

## Cutting a release

`tools/release/release` owns `VERSION` and `CHANGELOG.md`:

```bash
tools/release/release patch|minor|major
tools/release/release --notes 1.3.1
```

- The command refuses an empty `Unreleased` section, ambiguous headings, code/HTML opener lines that could hide a heading, and a version already in the changelog. It writes `VERSION` and the dated changelog section atomically and prints the release pull request body.
- The release names the AxiomSpec `EDITION` read from `AxiomSpec/qa/run_checks.py`; it never changes the edition.
- `VERSION` is never edited by hand.
- After the release PR merges, tag the release `vX.Y.Z`; `--notes X.Y.Z` prints the section for the GitHub release.
