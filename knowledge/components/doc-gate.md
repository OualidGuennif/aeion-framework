---
type: Component
title: "Doc gate"
description: "Reads and remembers the docs that cover a file, and refuses an edit until they were read in the session; enforce by default, warn or off by the owner."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../.claude/hooks/doc-gate.py
    title: "The doc gate hook"
  - resource: ../../tools/knowledge/doc-links
    title: "Coverage lookup reused by the gate"
  - resource: ../../.claude/hooks/aeion_settings.py
    title: "Settings reader for the gate mode"
---

# Doc gate

## Intent

Before an agent edits a file covered by a document, it reads that document. The gate remembers reads per session and names the missing documents in a refusal.

## Data sources

| Source | What is read | Owner | Freshness |
| --- | --- | --- | --- |
| `tools/knowledge/doc-links --for FILE` | docs whose `sources` list the file or a folder holding it | the repository | each gated edit |
| `Spec: knowledge/<doc>.md` headers | docs named by a new file being written | the agent | each Write |
| `axiom.lock.json` and its spec, when framework mode is on | local requirement briefs for `@req` annotations | the repository | each read/edit |
| `.aeion/settings.json` `doc_gate` | `enforce` (default), `warn` or `off` | the owner | each event |

## Inputs

- SessionStart startup/resume keeps the session's read set; compact/clear resets it. Each start gives the text of `engineering.md`, which then counts as read.
- The first Read of a code file gives the docs that cover it while they fit in 4,000 characters together (they count as read), and names the longer ones.
- PostToolUse Read or shell read of a Markdown file records it as read.
- PreToolUse Edit, MultiEdit, Write, NotebookEdit on covered code asks for missing docs; Claude Code also checks on ExitPlanMode for the key docs.
- `.claude/skills/okf-update/SKILL.md` guides doc updates after a change.

## Outputs

- `enforce`: exit 2 naming every unread covering doc and the owner switch `tools/aeion-settings doc-gate warn|off`.
- `warn`: allows the edit and prints one reminder after it.
- `off`: silent.
- Key docs for any code edit: `knowledge/policies/engineering.md`, and `knowledge/policies/owner-preferences.md` once it holds a preference; `security.md` for sensitive paths and `ui-ux.md` for interface files. After a compact or clear, `AGENTS.md` is asked again.
- Files under `knowledge/`, `work/`, Markdown files and files no doc covers are never gated by coverage.

## Invariants

1. A covered code file is refused in `enforce` until every covering doc was read in the session.
2. An unreadable settings file or an invalid mode leaves the gate in `enforce`.
3. If coverage cannot be computed, the edit is refused rather than allowed.

## Determinism

Depends only on the file tree, its headers and `sources`, the session's read log and the gate mode.

## Acceptance checks

- `python3 .claude/hooks/test_hooks.py`
- `python3 tools/knowledge/doc-links`
- `python3 tools/framework/tests/test_axiom_api.py`

## Out of scope

- Enforcing documentation quality beyond missing reads.
- Chasing edits made outside the available tools or by another user.
