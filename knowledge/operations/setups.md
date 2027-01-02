---
type: Runbook
title: "Setups: local, team, factory and framework"
description: "The repository's switches: local mode by default, team flow, factory profile and framework mode from the committed specification or a service."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../tools/aeion-settings
    title: "Owner settings switch"
  - resource: ../../tools/framework/serve
    title: "Local Docker service helper"
  - resource: ../../tools/framework/axiom-api
    title: "Requirement lookup client"
  - resource: ../components/framework-mode.md
    title: "Framework mode reference"
---

# Setups

The switches are independent and off unless the owner sets them.

| Switch | Off (default) | On |
| --- | --- | --- |
| Team flow | local commits; owner pushes | work on `develop`, review recorded before push, release PR to `main` |
| Factory profile | interactive human profile | headless sign-off receipt for a worker session |
| Framework mode | component docs only | requirement IDs from `axiom.lock.json` or a connected service |

## Local

Nothing to configure. Follow [getting started](getting-started.md). Optional git hooks:

```bash
git config core.hooksPath tools/git-hooks
```

## Team git flow

```bash
git config aeion.mode team
git config core.hooksPath tools/git-hooks
git switch -c develop
git push -u origin develop
```

From then on work is committed on `develop`; before each push run skill `pr-review` and record `Review: OK` for the exact commit in `.aeion/reviews/<sha>.md`. `tools/git-hooks/pre-push` refuses `develop` without it and any direct push to `main`. Releases use the project's own `tools/release/release` and a reviewed pull request to `main`. Return to local mode with `git config --unset aeion.mode`.

## Factory profile

```bash
AEION_PROFILE=factory tools/aeion-settings
AEION_PROFILE=factory tools/aeion-settings skills
tools/aeion-settings --profile factory
```

Saving the profile needs a terminal (over ssh: `ssh -t`); the variable does not. The factory profile enables headless sign-off and mutes human-only skills; the guards stay on, and a question of theirs is a refusal, since nobody can answer. Stop writes `.aeion/sign-off/<session>.json`; check it with `tools/aeion-settings sign-off <session>` or run checks on demand with `tools/aeion-settings sign-off <session> --run`. Return to the human profile with `--profile human`.

## Framework mode

This repository already has framework mode on from its committed lock: `axiom.lock.json` points at `spec/aeion-framework.spec.json` (`PROJECT-010`). Run:

```bash
python3 tools/aeion-settings
python3 tools/framework/axiom-api node REQ-001
```

`tools/framework/axiom-api node ID` answers from the file; graph-wide `context`, `trace` and `gaps` need a running service. The owner can serve the specification locally with `tools/framework/serve up` and connect it with `tools/aeion-settings framework <url>`; connecting is refused unless `/health/ready` answers with a supported version. Do not edit the committed specification from an agent session; use skill `framework` and `axiom-proposals.md` for disagreements. See [framework mode](../components/framework-mode.md).
