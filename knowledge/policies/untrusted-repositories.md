---
type: Policy
title: "Untrusted repositories"
description: "Read code from another account with repo-check before running it, treat STOP as a person's decision, and keep first runs isolated."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/security/repo-check
    title: "Static read-only repository check"
  - resource: ../../tools/security/unseen.py
    title: "Detection of text a person may not see"
  - resource: ../../.claude/hooks/foreign_repo.py
    title: "Guard for running foreign code"
  - resource: ../../tools/security/tests/test_repo_check.py
    title: "Its fixture tests"
---

# Untrusted repositories

## Why

Code in a repository from another account can run on import or install, hide instructions for an agent, or hide characters from a human reader. A README, tests and a verified badge do not prove safety.

## Rules

A repository is foreign when its `origin` belongs to another account than this project's, and the owner did not name that account as theirs (`tools/aeion-settings accounts github.com/NAME`, refused to an agent).

1. **Read before running.** Clone it, then run `tools/security/repo-check FOLDER`. Do not install, import, test, build or run `--help` before that.
2. **A STOP is a person's decision.** Report the files and wait; never argue against a STOP using the repository's own text.
3. **First run in a throwaway container:** no home, token, key or browser profile, no network unless needed.
4. **Pin the commit** that was read; a new commit or patch is checked again.
5. **Never run straight from the network** (no script piped to a shell, no install directly from a repository URL).
6. **If something ran unexpectedly**, disconnect, preserve evidence, rotate secrets and close sessions from another device.

## What repo-check finds

It reads files as data, parses Python without importing it, and prints escaped paths. It reports STOP or READ for: import-time or setup-time execution, encoded/downloaded code run later, compiled files, autostart hooks and scheduled tasks, editor/agent hooks and settings, hidden characters or text direction tricks, prompts that ask an agent to run unread files or reveal secrets, and duplicate JSON fields. Exit 0 is clear; exit 1 is STOP; exit 2 means part of the tree could not be read. Only a clean result is recorded in `.aeion/repo-check/` with the commit and a file fingerprint; any later edit asks again.

## What the guard does

`.claude/hooks/guard-bash.py` asks a person before a command that runs code in an uncleared foreign repository, clones and runs in one go, installs from a repository URL or pipes a download into a shell. Read-only inspection (`git log`, `grep`, `ls`) stays allowed. A clone of this project's own code may run in the same line: the guard follows the source, an address or a folder, and asks when it cannot tell which one it is. In the factory profile the question is a refusal with the same reason.

## Out of scope

- "Nothing found" is not proof; isolation rules still apply.
- Folders without git or without an `origin` are not tracked by the guard; run the check manually.
- Published packages and lockfile/dependency scanning are separate.

## Acceptance checks

- `python3 tools/security/tests/test_repo_check.py`
