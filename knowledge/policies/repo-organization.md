---
type: Policy
title: "Repository organization"
description: "The project's real folder layout, dependency direction and growth limits."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../AGENTS.md
    title: "Repository map and rules"
  - resource: ../../tools/repo-health/repo-health
    title: "Structural health check"
  - resource: ../../AxiomSpec
    title: "Self-contained AxiomSpec package"
  - resource: ../../server
    title: "Reference HTTP and MCP service"
  - resource: ../../spec
    title: "Repository self-specification"
  - resource: ../../playbooks
    title: "Agent playbooks"
  - resource: ../../tools
    title: "Repository checks, templates and framework tools"
---

# Repository organization

## Top level

This repository has these source roots and documentation folders:

- `AxiomSpec/` — the self-contained AxiomSpec 0.3 package: schemas, `axiom.py`, API contracts, docs, QA suite and examples. It never reads parent folders.
- `server/` — the FastAPI and MCP reference service (`server/axiom_service/`) and its tests (`server/tests/`).
- `spec/` — the project's own AxiomSpec self-specification `aeion-framework.spec.json`, vouched for by root `axiom.lock.json`.
- `playbooks/` — procedures for adopting and using AxiomSpec.
- `tools/` — repository checks, the project's own release tool (`tools/release/`), and the adopted template tools (`tools/agents`, `tools/context`, `tools/framework`, `tools/git-hooks`, `tools/knowledge`, `tools/repo-health`, `tools/security`).
- `knowledge/` — OKF policy, component and operation docs.
- `.claude/`, `.codex/`, `.pi/`, `.opencode/`, `.dsh/`, `.devin/`, `.factory/`, `.grok/`, `.agents/` — agent hooks, skills and native connectors.

Keep at most nine top-level folders excluding folders marked `export-ignore`; `tools/repo-health/repo-health` enforces that cap.

## Dependency direction

- `AxiomSpec/` is standalone; neither it nor its QA reads the repository around it.
- `server/axiom_service/` depends on the packaged contract and its own store code, not on docs or tests.
- `tools/` scripts and hooks are operational helpers; they read project files but never modify another tool's state silently.
- Shared rules live once in `AGENTS.md` and `knowledge/`; skills and connectors link to them instead of copying.

## As the project grows

- A folder above about 25 source files is split by feature; a file above about 600 lines is split along a real seam (`repo-health` warns there, fails past 1,500 lines). Keep comments under 20 consecutive lines.
- Generated files (`__pycache__`, `.pyc`, `.venv`, ignored `.aeion/` and `work/`) stay untracked.
- A new top-level folder adds its line to the repository map in `AGENTS.md` in the same change.
- A move updates references in build files, container scope, CI, docs and hooks together; update the Docker COPY whitelist if the image must contain the moved path.
- Delete dead pointers and duplicated maps before adding new ones.
