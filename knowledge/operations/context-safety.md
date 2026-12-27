---
type: Runbook
title: "Context safety and handover"
description: "The shared 410k/450k/500k thresholds, handover files, checkpoint command and compaction limits across supported harnesses."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../.claude/hooks/context-budget.py
    title: "Claude Code context budget hook"
  - resource: ../../.claude/hooks/handovers.py
    title: "Handover skeleton, pruning and staleness"
  - resource: ../../tools/context/budget.py
    title: "Budget state and checkpoint command"
  - resource: ../../tools/context/run
    title: "Managed Claude Code launcher"
  - resource: ../../tools/agents/tests/leak-guard.mjs
    title: "Test guard against leaked handover state"
  - resource: ../../tools/context/tests/test_budget.py
    title: "Budget regression tests"
---

# Context safety and handover

## Thresholds

The same numbers apply to every supported harness: notice at **410k**, handover and compaction at **450k**, force closure at **500k**. Models with smaller windows compact at their own ceiling first. A fresh session after compaction starts near 100k, so 450k leaves about 350k of work between compactions.

- Claude Code enables native auto-compaction at 450,000 tokens and runs `.claude/hooks/context-budget.py`.
- Codex uses the same thresholds through `tools/agents/hook.py` and `.codex/config.toml` (`model_context_window = 620000`, auto-compact at 450000).
- OpenCode, Pi, dsh, Droid, Antigravity and Grok read their own token measures through the adapter; a harness that compacts before a verified handover resumes with closure still owed.

## Handover and checkpoint

Before a compaction at 450k, fill `work/handovers/<session-id>.md`, update `work/current.md` and affected docs, then run:

```bash
python3 tools/context/budget.py checkpoint --session <id> --base <git-ref> --verify
```

`--base` is used when git is active; a plain folder skips the diff checks. The handover has these headings, with every `TODO:` replaced:

```markdown
## Scope
## Completed
## Remaining
## Constraints
## Evidence
```

- The checkpoint runs knowledge, link and health checks and binds the receipt to the tree bytes and handover hash.
- Later edits invalidate the receipt except where a harness keeps a verified 450k handover until its own compaction.
- The handover stays under 32 KiB with lines under 1,000 characters.
- A handover is "behind" when HEAD or `work/current.md` moved after verification; session start and Stop name it.
- Unfilled skeletons older than seven days are pruned; `repo-health` warns past 20.

## At 500k

At an observed 500k, code edits stay closed and only the handover, docs, task state, checks and checkpoint remain available. The adapter asks for compaction after the handover is verified; a compaction that already ran leaves closure owed until the checkpoint passes on the new tree.

## Limits

- This is checkpoint-based enforcement, not a hard pre-request token ceiling. A large tool result or response can cross a threshold before the next hook runs.
- `tools/context/run --strict` refuses execution rather than claiming unsupported strict admission. It also refuses explicit compaction overrides and missing native compaction settings.
- Read [bounded intake](../policies/bounded-intake.md) to keep results small, and [framework mode](../components/framework-mode.md) for `@req` briefs.

## Acceptance checks

- `python3 tools/context/tests/test_budget.py`
- `python3 tools/agents/tests/test_hooks.py`
- `node tools/agents/tests/test_pi.mjs`
- `node tools/agents/tests/test_opencode.mjs`
