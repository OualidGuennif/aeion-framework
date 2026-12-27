---
type: Component
title: "Aeion packs"
description: "Optional aeion-pack/v1 loader in .claude/hooks/aeion_packs.py; this repository has no packs directory and uses the built-in profile skill sets."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../../.claude/hooks/aeion_packs.py
    title: "Pack loader and validator"
---

# Aeion packs

## Intent

Allow a repository that ships `packs/<id>/pack.toml` to define its profile skill sets and checks declaratively. This repository has no `packs/` directory, so the loader is inactive and `aeion_settings.skill_set` uses its built-in human and factory skill sets.

## Data sources

- `packs/<pack-id>/pack.toml` and referenced formulas, when such a directory exists; absent here.
- `.agents/skills/` for skill-name validation when packs are present.

## Inputs

- `resolve_profile_pack(root, profile)` and `load_pack(root, pack_id)` called by `.claude/hooks/aeion_settings.py`.
- `validate_all_packs(root)` for explicit validation.

## Outputs

- A validated pack summary with a deterministic SHA-256 fingerprint, or `(None, None)` when `packs/` is absent.
- A fail-closed `PackError` for an invalid or symlinked pack; the caller falls back to the human profile.

## Invariants

1. Files are read with `O_NOFOLLOW` and bounded to 64 KiB.
2. Unknown schema, profile, roles or formula handlers are refused.
3. Without a `packs/` directory, the built-in human and factory skill sets apply unchanged.

## Determinism

Pure function of the pack files under `packs/`; a missing directory yields no pack.

## Acceptance checks

- `python3 tools/framework/tests/test_settings.py` covers profile skill sets without a packs directory.
- `python3 .claude/hooks/test_hooks.py` covers the shared hooks.

## Out of scope

- Shipping default packs; this repository keeps the built-in fallback.
- Downloading or generating packs.
