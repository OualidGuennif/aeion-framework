---
type: Runbook
title: "Updating a project to a new template release"
description: "Use tools/agents/template-update from a template checkout to move this repository's untouched template files to a newer release while keeping project-owned text."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/agents/template-update
    title: "The update tool"
  - resource: ../../tools/agents/connectors.py
    title: "Contract, merge and wiring lists"
  - resource: ../../tools/agents/refs.py
    title: "Reference reader"
  - resource: ../../.agents/skills/template-update/SKILL.md
    title: "The skill that runs it"
---

# Updating a project to a new release

The project's own text wins. A connector belongs to the template; `AGENTS.md`, `VERSION`, `CHANGELOG.md`, `.aeion-template`, `work/` and the project's own knowledge belong to the project.

## File classes

| Class | Files | Rule |
| --- | --- | --- |
| Contract | `CONTRACT` in `tools/agents/connectors.py`: hooks, adapters, plugins and shared readers | template wins byte for byte |
| Merge | `AGENTS.md` and merged native configs (`.claude/settings.json`, `.codex/config.toml`, `.devin/config.json`) | project wins; template changes arrive as proposals |
| Project-owned | `VERSION`, `CHANGELOG.md`, `.aeion-template`, `work/`, `knowledge/spec` or this repository's `spec/` and `axiom.lock.json` | never written |
| Knowledge | the template's other `knowledge/` docs | untouched copies follow the release; edited docs are listed, never merged |
| Three-way | other template files: hooks, skills, tools, CI, guides | untouched/older copies take the release; edits merge; conflicts keep the project file and a proposal |

## Steps

1. Prepare from a Æion Template checkout with the target tag fetched; the project tree must be committed.
2. Preview: `tools/agents/template-update --ref vX.Y.Z --root ../aeion-framework --check`. Read the baseline (from `.aeion-template` here, currently `v6.2.0 681206471ca62f3eaf2289e20806caa8bcf730d3`), release notes and groups.
3. Stop and report to the owner what needs a human (merge, conflict, review, migrate); wait for yes.
4. Run the same command without `--check`. Proposals land under `.aeion/template-update/<ref>/` (ignored).
5. Resolve one file at a time: keep project intent for conflicts, merge AGENTS/settings by hand, review knowledge only where a stated fact changed. Migrations such as `git config aeion.mode team` are run by the owner.
6. Verify with `tools/agents/adapter-check --root ../aeion-framework --ref vX.Y.Z` from the template checkout, then this repository's checks in [build and test](build-and-test.md). `VERSION` must be unchanged by the update.
7. Commit as `chore: update Æion Template to vX.Y.Z`, listing manual merges.

## What it never does

- Rewrite `AGENTS.md`, edited knowledge docs, `VERSION`, `CHANGELOG.md` or the project's AxiomSpec.
- Write through a symlink or a non-regular file, or write on a guessed partial baseline.
- Resolve conflicts by deleting project lines or run an owner migration.

## Acceptance checks

- `python3 tools/agents/tests/test_template_update.py`
- `python3 tools/agents/tests/test_adapter_check.py`
