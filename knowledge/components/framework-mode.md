---
type: Component
title: "Framework mode and owner settings"
description: "Owner settings in .aeion/settings.json and framework mode from the committed axiom.lock.json and its specification, or from an aeion-framework service."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../.claude/hooks/aeion_settings.py
    title: "Single settings and specification reader"
  - resource: ../../tools/aeion-settings
    title: "Owner switch and status command"
  - resource: ../../tools/framework/axiom-api
    title: "Requirement lookup client"
  - resource: ../../tools/framework/serve
    title: "Docker helper to serve the project specification"
  - resource: ../../tools/framework/spec
    title: "Registry pull command"
  - resource: ../../tools/framework/tests/test_settings.py
    title: "Settings regressions"
  - resource: ../../tools/framework/tests/test_axiom_api.py
    title: "Client regressions"
  - resource: ../../spec/aeion-framework.spec.json
    title: "The repository self-specification PROJECT-010"
  - resource: ../../axiom.lock.json
    title: "Lock vouching for the self-specification"
---

# Framework mode and owner settings

## Intent

Let agents read requirement text and change scope before changing behavior, while keeping service addresses and execution settings under the owner's control.

## Data sources

| Source | What is read | Owner | Freshness |
| --- | --- | --- | --- |
| `.aeion/settings.json` (ignored local state) | `doc_gate`, `framework`, `framework_snapshot`, `profile` | owner via `tools/aeion-settings` | each read |
| `AEION_FRAMEWORK_URL`, `AEION_FRAMEWORK_SNAPSHOT`, `AEION_PROFILE`, `AEION_FRAMEWORK_TOKEN` | per-process overrides / gateway token | caller environment | each read |
| `axiom.lock.json` at root, in `spec/` or `knowledge/spec/` | `spec_path`, fingerprint, project and version | repository | each event needing the spec |
| the file named by the lock, at most 1 MiB | specification objects; this repository uses `spec/aeion-framework.spec.json` | repository | each read; fingerprint checked |
| committed code | `@req` annotations naming requirements | repository | session start and file reads |

## Inputs

- `tools/aeion-settings` shows the gate mode, profile, framework state and any local specification.
- A change needs a terminal (over ssh: `ssh -t`); showing does not.
- `tools/aeion-settings doc-gate enforce|warn|off`, `profile human|factory`, `skills [--json]`.
- `tools/aeion-settings accounts github.com/NAME ...`: the owner's other accounts ([untrusted repositories](../policies/untrusted-repositories.md)); `accounts off` removes them.
- `tools/aeion-settings framework [URL] [--snapshot DIGEST|current]`, or `framework off`.
- `tools/framework/axiom-api ready | node ID | context IDS | trace ... | gaps ...`.
- `tools/framework/serve check | up [FOLDER ...] | down` serves a specification from Docker on this machine.
- `tools/framework/spec list | pull` talks to an organization registry when `AEION_REGISTRY` is set.

## Outputs

- Local mode: when no service address is set and a valid lock is present, session start reports `framework: from <path> in this repository (...), no service needed`; `node` answers from the file, while graph-wide `context`, `trace` and `gaps` need a service.
- Service mode: connecting saves the address only after `/health/ready` returns a supported aeion-framework version (1.1 up to 2.0; tested 1.1.11).
- The gate and other tools refuse agent writes to `.aeion/settings.json` and owner commands that change settings.
- A token is sent only over https or to this machine, never followed across redirects and never through a proxy for loopback.

## Invariants

1. Unreadable settings fail closed: gate enforces, framework mode off, profile human.
2. A specification is trusted only when its lock fingerprint, project id and version match.
3. A malformed address is refused and never replaces a valid state.
4. The token never enters a file or output and never travels unencrypted off this machine.

## Determinism

Settings and local specification answers are pure functions of the files; network answers are bounded by short timeouts.

## Acceptance checks

- `python3 tools/aeion-settings`
- `python3 tools/framework/axiom-api node REQ-001`
- `python3 tools/framework/tests/test_settings.py`
- `python3 tools/framework/tests/test_axiom_api.py`
- `python3 AxiomSpec/axiom.py check spec/aeion-framework.spec.json`

## Out of scope

- Storing an API address in a committed file.
- Editing the committed specification from an agent session; disagreements go to `axiom-proposals.md`.
- Installing or administering a remote registry.
