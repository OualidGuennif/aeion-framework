---
type: Policy
title: "Bounded tool intake"
description: "Keep tool output bounded: prefer targeted reads and summaries over whole-file dumps, with shared guard limits and advisory feedback."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../.claude/hooks/token-feedback.py
    title: "Narration and redundant-write feedback"
  - resource: ../../.claude/hooks/guard-path.py
    title: "Read and search size guard"
  - resource: ../../.claude/hooks/guard-bash.py
    title: "Shell dump guard"
  - resource: ../../.claude/hooks/session-start.py
    title: "Session start intake notice"
---

# Bounded tool intake

## Intent

Keep useful evidence in context. Prefer `head`, `tail`, `rg -n`, `wc`, `sed -n` and bounded Read windows over full dumps. For analysis, print a small summary or count.

## Inputs and defaults

- Ordinary full reads or dumps are limited to **64 KiB / 400 lines**.
- Read windows use a positive `limit` and non-negative `offset`, at most 400 lines and 64 KiB.
- Grep/search uses an explicit positive limit of at most 400, or a count/files mode; an unlimited content search is refused.
- Recursive shell searches and searches outside a git work tree are checked for secret paths with a bounded walk (10,000 entries).
- Images in supported harnesses have a bounded size and per-epoch read budget where the adapter documents one.

## Outputs and refusals

- An oversized read or dump exits 2 with a short alternative such as `head -n 80`, `head -c 65536`, `tail -n 80` or `wc -l`.
- The refusal names the cause (file size, variable/glob path, a `cat` after a `cd` that may lead anywhere) and keeps tests runnable. A limiter counts for its own pipeline only, wherever it stands in the command.
- `token-feedback.py` never blocks: it adds at most one reminder per turn when a turn contains excessive narration and warns when a Write resends 200+ lines of an existing file that Edit would change more cheaply.
- `prompt-defense.py` scans at most 256 KiB of a tool result and only advises ([security](security.md#untrusted-input-and-prompt-defense)).

## Invariants

1. Secret refusals still win when a command also has a limiter.
2. Native tool range and count fields are preserved by the adapters.
3. Secrets are never read to judge a path or search filter.

## Determinism

Decisions use local file metadata and bounded reads; no model or extra package is involved.

## Acceptance checks

- `python3 .claude/hooks/test_hooks.py`
- `python3 tools/agents/tests/test_hooks.py`
- `python3 tools/agents/tests/test_prompt_defense.py`

## Out of scope

- Rewriting tool output or installing output virtualization.
- A complete shell parser or a hard absolute token ceiling.
