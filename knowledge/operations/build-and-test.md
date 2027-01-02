---
type: Runbook
title: "Build and test"
description: "Every check of this repository, the pre-commit hooks, session-start behavior and CI."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../.claude/hooks/session-start.py
    title: "Session start context hook"
  - resource: ../../.claude/hooks/after-edit.py
    title: "After-edit feedback hook"
  - resource: ../../.claude/hooks/project_files.py
    title: "Shared project file enumeration"
  - resource: ../../.claude/hooks/sign-off.py
    title: "Stop sign-off hook"
  - resource: ../../tools/git-hooks/pre-commit
    title: "Pre-commit checks"
  - resource: ../../tools/git-hooks/machine-hook
    title: "Runs the machine's own git hook first"
  - resource: ../../tools/isolated_git.py
    title: "Keeps a caller's git settings out of the tests"
  - resource: ../../tools/knowledge/stale
    title: "Knowledge review-date check"
  - resource: ../../tools/knowledge/orphans
    title: "Unreachable knowledge doc check"
  - resource: ../../tools/knowledge/knowledge-check
    title: "Knowledge format check"
  - resource: ../../tools/knowledge/doc-links
    title: "Docs to code link check"
  - resource: ../../tools/repo-health/repo-health
    title: "Repository health scorecard"
---

# Build and test

Python 3.14+ is required for the hooks and checks. Run commands from the repository root.

## Repository checks

| Check | Command |
| --- | --- |
| AxiomSpec package QA | `(cd AxiomSpec && python3 qa/run_checks.py)` |
| Repository guides and playbooks | `python3 tools/check_repo.py` |
| Reference service tests | `python3 -m unittest discover -s server/tests` |
| Self-specification valid | `python3 AxiomSpec/axiom.py check spec/aeion-framework.spec.json` |
| Hook suite | `python3 .claude/hooks/test_hooks.py` |
| Knowledge format and caps | `python3 tools/knowledge/knowledge-check` |
| Knowledge/code links | `python3 tools/knowledge/doc-links` |
| Repository health | `python3 tools/repo-health/repo-health` |
| Stale knowledge dates | `python3 tools/knowledge/stale` |
| Unreachable knowledge docs | `python3 tools/knowledge/orphans` |
| Added-line crypto check | `python3 tools/security/crypto-check --diff BASE` |
| Foreign repository read | `python3 tools/security/repo-check FOLDER` |

CI (`.github/workflows/qa.yml`) runs the package QA, `tools/check_repo.py`, the service tests, the container qualification, and a job step for `knowledge-check`, `doc-links` and `.claude/hooks/test_hooks.py`.

## Tool test suites

Each test file runs directly with Python or Node:

- `python3 .claude/hooks/test_hooks.py`, `test_command_effects.py`, `test_token_feedback.py`
- `python3 tools/agents/tests/test_hooks.py`, `test_odd_events.py`, `test_prompt_defense.py`, `test_pi_rpc.py`, `test_dsh_install.py`, `test_adapter_check.py`, `test_template_update.py`
- `node tools/agents/tests/test_pi.mjs`, `node tools/agents/tests/test_opencode.mjs`, `node tools/agents/tests/test_dsh.mjs`
- `python3 tools/context/tests/test_budget.py`
- `python3 tools/framework/tests/test_settings.py`, `test_axiom_api.py`, `test_spec.py`, `test_serve.py`, `test_spec_change.py`, `test_spec_signoff.py`
- `python3 tools/git-hooks/tests/test_pre_push.py`, `test_machine_hooks.py`
- `python3 tools/knowledge/tests/test_knowledge_check.py`, `test_doc_links.py`, `test_stale.py`, `test_orphans.py`, `test_public_docs.py`
- `python3 tools/repo-health/tests/test_repo_health.py`
- `python3 tools/security/tests/test_crypto_check.py`, `test_repo_check.py`

Each hook and adapter reads paths from the project root and keeps per-session state in the temporary folder, except ignored `.aeion/` state. Test suites clear inherited `AEION_*` variables and isolate temporary state.

## Hooks and git hooks

- `.claude/settings.json` registers SessionStart, PreToolUse, PostToolUse, Stop, UserPromptSubmit, PreCompact and SubagentStop hooks.
- The shared adapter `tools/agents/hook.py` gives Codex, OpenCode, Pi, dsh, Devin, Droid, Antigravity and Grok the same guards, edit feedback, doc gate and handover checkpoints.
- The pre-commit hook (`git config core.hooksPath tools/git-hooks`) runs `knowledge-check`, `doc-links` and `repo-health`, then gitleaks on what is staged where it is installed, and names the docs a change left behind. The pre-push hook enforces the team review gate. Each hook first runs the one of the same name in the folder that your account or system names in its own `core.hooksPath` (`tools/git-hooks/machine-hook`), and refuses what that one refuses.
- `work/current.md` is local task state, ignored by git. Session start creates it when missing and `knowledge-check` fails if it is tracked.

## Session start and sign-off

- Session start prints at most 25 lines: intake limits, Python version notice, flow mode, git status, last commits, doc-gate/framework/profile settings, open tasks and the repo-health summary.
- The Stop hook reminds once per state about unread key docs, changelog lines, covering docs or stale handovers. In the factory profile it runs headlessly and writes `.aeion/sign-off/<session>.json`, checked with `tools/aeion-settings sign-off <session>`.
- `tools/knowledge/doc-links --diff BASE` fails when changed code's covering doc neither changed nor carries a `Docs-Checked:` commit trailer.
