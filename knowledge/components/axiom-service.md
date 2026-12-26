---
type: Component
title: "Axiom Service"
description: "Reference FastAPI and MCP server exposing immutable AxiomSpec 0.3 snapshots in sandbox (read-only) and organization modes."
status: stable
generated:
  by: aeion-framework/1.1.11
  at: 2026-12-22T17:00:00Z
sources:
  - id: service
    resource: ../../server/axiom_service/service.py
    title: "Transport-neutral service behavior and snapshot resolution"
  - id: app
    resource: ../../server/axiom_service/app.py
    title: "FastAPI HTTP and MCP transport layer"
  - id: tests
    resource: ../../server/tests/test_service.py
    title: "HTTP, MCP, sandbox and organization contract tests"
  - id: self-spec
    resource: ../../spec/aeion-framework.spec.json
    title: "Self-specification PROJECT-010 (AxiomSpec 0.3)"
---

# Axiom Service (`server/axiom_service/`)

## Intent

Serve AxiomSpec 0.3 releases over HTTP (`/v1/...`) and Streamable HTTP MCP (`/mcp/`) with a single transport-neutral core (`Service`), giving coding agents bounded, deterministic requirement lookups (`sandbox` mode) and organizations content-addressed release/approval management (`organization` mode).

## Data sources

- File-backed release store (`--store PATH`), content-addressed by canonical SHA-256 digest (`release_store.py`).
- Optional local repository path (`--repository PATH`, sandbox mode only) scanned for `@req` code annotations (`graph_index.py`).
- Optional operator genesis pins (`--trusted-genesis PROJECT=DIGEST`).
- OpenAPI 3.1 contract (`AxiomSpec/api/openapi.json`).

## Inputs

- Read operations (both modes): `GET /health/live`, `GET /health/ready`, `GET /v1/openapi.json`, `GET /v1/snapshots`, `GET /v1/snapshots/{digest}/{index|nodes/{id}|context|trace|gaps}`, plus MCP tools (`axiom_lookup`, `axiom_context`, `axiom_trace`, `axiom_gaps`).
- Organization operations (`organization` mode only): projects, releases (`GET`/`PUT`), approvals (`GET`/`PUT`), verdicts, signing statements, `compare`, `impact`, `POST /v1/candidates`, plus authoring MCP tools.

## Outputs

- Strict JSON answers with `ETag` (`public, max-age=31536000, immutable` for release-only reads addressed by digest; `no-cache` for `current` or code-dependent reads; `no-store` for all when `AXIOM_TOKEN` is set).
- RFC 9457 Problem documents (`application/problem+json`) with stable error `code`:
  - `400 SNAPSHOT_REQUIRED` when `current` is requested on an `organization` service (distinct from `404 NOT_FOUND` for an unknown requirement ID inside a resolved snapshot).
  - `404 NOT_FOUND` for unknown snapshots or unknown node IDs.
  - `415 UNSUPPORTED_MEDIA_TYPE` for writes not declaring `application/json`.
  - `421 INVALID_HOST` for unexpected `Host` headers on REST and MCP.
  - `422 INVALID_DOCUMENT` / `RESPONSE_TOO_LARGE`, `409 STORE_CONFLICT`, `503 CODE_UNAVAILABLE` / `OVERLOADED` / `STORAGE_UNAVAILABLE`.

## Invariants

1. `current` resolves only in `sandbox` mode (`self.only is not None`); in `organization` mode it always fails with `400 SNAPSHOT_REQUIRED` (`REQ-001`, `REQ-002`).
2. Sandbox mode exposes zero write or organization routes (`REQ-012`).
3. Every REST and MCP route (except health probes) rejects unexpected `Host` headers with `421 INVALID_HOST` (`REQ-005`).
4. A missing or unreadable scanned source path yields `503 CODE_UNAVAILABLE`, never a stale or empty scan (`REQ-004`).
5. No database, clock, or mutable in-place file rewrite is used; unknown never counts as pass (`REQ-008`, `REQ-010`).

## Determinism

Pure function of store files, genesis pins, and current source tree bytes; identical store inputs produce identical canonical digests, query answers, and verdicts.

## Acceptance checks

- `(cd AxiomSpec && python3 qa/run_checks.py)` exits `0`.
- `python3 tools/check_repo.py` exits `0`.
- `python3 -m unittest discover -s server/tests` exits `0`.
- `python3 AxiomSpec/axiom.py check spec/aeion-framework.spec.json` exits `0`.

## Out of scope

- End-user authentication or authorization (handled by the gateway in front of the service, `AX-K-009`).
- Storing operational telemetry or runtime metrics (belongs to external observability layers).
