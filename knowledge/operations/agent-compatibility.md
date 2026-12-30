---
type: Runbook
title: "Agent compatibility and connectors"
description: "One maintained instruction, skill and hook source, plus native connectors and launch commands for each supported coding agent."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/agents/hook.py
    title: "Native payload adapter"
  - resource: ../../tools/agents/run
    title: "Managed agent launcher"
  - resource: ../../tools/agents/pi-rpc
    title: "Headless Pi RPC runner"
  - resource: ../../tools/agents/adapter-check
    title: "Connector drift check"
  - resource: ../../tools/agents/dsh-install
    title: "Tag-pinned dsh desktop plugin installer"
  - resource: ../../tools/agents/template-update
    title: "Project updater"
  - resource: ../../tools/agents/connectors.py
    title: "Connector, wiring and merge file lists"
  - resource: ../../tools/agents/refs.py
    title: "Reading git references without a checkout"
  - resource: ../../tools/agents/tests/test_pi_rpc.py
    title: "Pi RPC fixture tests"
  - resource: ../../.codex
    title: "Codex config, hooks and integration note"
  - resource: ../../opencode.json
    title: "OpenCode native config"
  - resource: ../../.opencode
    title: "OpenCode plugin and integration note"
  - resource: ../../.pi
    title: "Pi extension and integration note"
  - resource: ../../.dsh
    title: "DeepSeek Harness patch and plugin"
  - resource: ../../.devin
    title: "Devin hook registrations and config"
  - resource: ../../.factory
    title: "Droid hook settings and note"
  - resource: ../../.grok
    title: "Grok hook registrations"
  - resource: ../../.agents/hooks.json
    title: "Antigravity hook registrations"
---

# Agent compatibility and connectors

`AGENTS.md`, `knowledge/`, skills under `.claude/skills/` (linked from `.agents/skills/`) and the Python hooks are maintained once. Each harness loads its native configuration and calls `tools/agents/hook.py` with its provider name.

## Shared contract

- `.claude/skills/` is the maintained skill source; `.agents/skills/` links to selected skill folders and holds `template-update/SKILL.md` directly.
- `.claude/settings.json` is the Claude Code hook registration; `CLAUDE.md` links to `AGENTS.md`.
- The adapter translates each harness's tool names and payload shape into the shared guard, doc-gate, edit-feedback and context hooks. A broken adapter fails closed on tool calls.
- A folder or config file existing is not proof that hooks are trusted and loaded. Check with a harmless refused action such as asking the agent to read `.env`.
- Native model, provider, account and authentication settings belong to the user, never to the repository.

## Harness map

| Harness | Files | Launch / trust |
| --- | --- | --- |
| Claude Code | `.claude/settings.json`, `.claude/hooks/`, `.claude/skills/` | `tools/agents/run claude`; check `/hooks` |
| Codex | `.codex/config.toml`, `.codex/hooks.json`, `.agents/skills/` | `tools/agents/run codex`; trust project and enable hooks in `/hooks` |
| OpenCode 2.1.4+ | `opencode.json`, `.opencode/plugins/template/` | `tools/agents/run opencode`; `--isolated` uses `.aeion/opencode` |
| Pi 1.4.0+ | `.pi/extensions/template/`, `.agents/skills/` | `tools/agents/run pi`; trust project so the extension loads |
| DeepSeek Harness (dsh) 0.2.1+ | `.dsh/template.patch.yml`, `.dsh/plugins/template/` | `tools/agents/run dsh [web\|headless]`; install helper `tools/agents/dsh-install` |
| Devin CLI | `.devin/hooks.v1.json`, `.devin/config.json` | approve project hooks |
| Droid (factory.ai) | `.factory/settings.json` | approve project hooks |
| Google Antigravity | `.agents/hooks.json` | trust the folder |
| Grok | `.grok/hooks/template.json` | trust the folder; `/hooks` lists it |

## Launchers and checks

- `tools/agents/run <agent> [native args]` changes to the project root and launches the native CLI with its connector; it installs nothing and reports a missing binary in one line.
- `tools/agents/pi-rpc` runs one headless Pi RPC prompt with the extension, waits through settlement compaction and resumes within the same process.
- `tools/agents/adapter-check --root <project>` compares connector copies byte for byte against a reference and verifies every script path named by a native config exists. Run it from the template checkout, not from the project copy it is checking.
- `tools/agents/connectors.py` is the single list of contract, wiring and merge files. `tools/agents/template-update` uses it; see [template update](template-update.md).
- `.codex/README.md`, `.opencode/README.md`, `.pi/README.md` and `.factory/README.md` describe harness-specific limitations.

## Context and guards

All harnesses share the guards in [security](../policies/security.md), the doc gate in [doc gate](../components/doc-gate.md), edit feedback and the checkpoint rules in [context safety](context-safety.md). Claude Code remains the reference implementation; other adapters are qualified by their tests and do not claim behavior their native host does not expose.

A guard's question to a person cannot pass through the adapter: the call is refused with the guard's reason. OpenCode reports a compaction before it runs; Antigravity reports none, so what was read before one still counts there.

## Acceptance checks

- `python3 .claude/hooks/test_hooks.py`
- `python3 tools/agents/tests/test_hooks.py`
- `python3 tools/agents/tests/test_odd_events.py`
- `python3 tools/agents/tests/test_prompt_defense.py`
- `python3 tools/agents/tests/test_pi_rpc.py`
- `node tools/agents/tests/test_pi.mjs`
- `node tools/agents/tests/test_opencode.mjs`
- `node tools/agents/tests/test_dsh.mjs`
