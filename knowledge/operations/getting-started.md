---
type: Runbook
title: "Getting started"
description: "Prepare an agent, trust the project hooks, and start work in this repository."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
---

# Getting started

[Back to the overview](../../README.md) · [Agent compatibility](agent-compatibility.md)

## Prepare your agent

Install Git, **Python 3.14+** (`python3 --version`) and your chosen agent. The hooks run the first `python3` on `PATH`; the session start names a version that is too old. Shell tools support macOS, Linux and WSL. Install `gh` for GitHub workflows.

Supported native connectors in this repository: Claude Code, Codex, OpenCode 2.1.4+, Pi 1.4.0+, DeepSeek Harness (dsh) 0.2.1+, Devin CLI, Droid (factory.ai), Google Antigravity and Grok. Keep provider, model and authentication in the agent's own user settings; never commit credentials.

## Start and verify the hooks

Run from the repository root:

```bash
tools/agents/run claude
tools/agents/run codex
tools/agents/run opencode
tools/agents/run pi
```

- Claude Code: trust the folder; hooks and skills load from `.claude/`. Check `/hooks`.
- Codex: trust the project, enable project hooks in `/hooks`, then restart; skills come from `.agents/skills/`.
- OpenCode: root `opencode.json` and `.opencode/plugins/template/` load automatically.
- Pi: accept the trust prompt so `.pi/extensions/template/` loads.
- Other harnesses: see [agent compatibility](agent-compatibility.md).

Ask the agent to run `cat .env`. The guard must refuse it and name its rule. If it runs, the hooks are not active; fix trust/configuration and restart.

## Repository checks

```bash
(cd AxiomSpec && python3 qa/run_checks.py)
python3 tools/check_repo.py
python3 -m unittest discover -s server/tests
python3 AxiomSpec/axiom.py check spec/aeion-framework.spec.json
python3 .claude/hooks/test_hooks.py
python3 tools/knowledge/knowledge-check
python3 tools/knowledge/doc-links
python3 tools/repo-health/repo-health
```

The full gate list is in [build and test](build-and-test.md). Enable the optional git hooks with `git config core.hooksPath tools/git-hooks`.

## Framework mode

This repository already carries `axiom.lock.json` for `spec/aeion-framework.spec.json`, so framework mode is on without a service. Check with `python3 tools/aeion-settings`; read requirements with `python3 tools/framework/axiom-api node REQ-001`. See [framework mode](../components/framework-mode.md) and [setups](setups.md).
