# Changelog

Every notable change, newest first ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
[SemVer](https://semver.org/)). Each change adds its line under Unreleased; `tools/release/release`
dates them at release time.

`VERSION` numbers the releases of this repository. The AxiomSpec package keeps its own number, its
edition, which changes only when the package does: each release names the edition it carries, and
[AxiomSpec/REVIEW.md](AxiomSpec/REVIEW.md) records every edition in detail.

## [Unreleased]

- Improved: the service runs on fastapi 0.168.3, mcp 2.4.0 and starlette 1.11.2, and the package QA on cryptography 51.0.1. (#33)
- Fixed: `/mcp/` refuses a GET at once, so a client that stays connected no longer takes a place in the service. (#33)

## [1.4.4] - 2027-01-02

- Package: AxiomSpec edition 1.3.0.
- Improved: the hooks and skills of aeion-template v6.5.2, for the agents that work here. The package, the service and its image do not change.

## [1.4.3] - 2027-01-02

- Package: AxiomSpec edition 1.3.0.
- Improved: CI checks that git ignores the `.env` files of this repository and keeps `.env.example`. (#29)

## [1.4.2] - 2026-12-31

- Package: AxiomSpec edition 1.3.0.
- Improved: the reference service runs on uvicorn 0.58.0. (#27)

## [1.4.1] - 2026-12-30

- Package: AxiomSpec edition 1.3.0.
- Improved: the hooks and skills of aeion-template v6.4.2, for the agents that work here. The package, the service and its image do not change.

## [1.4.0] - 2026-12-29

- Package: AxiomSpec edition 1.3.0.
- Package: AxiomSpec edition 1.3.0.
- Added: `axiom.py new` makes a specification from a plain list of rules, one requirement for each. (#23)
- Improved: `axiom.py check` names the object of each reference fault. (#23)

## [1.3.2] - 2026-12-27

- Package: AxiomSpec edition 1.2.0.
- Added: the hooks, skills and guides of aeion-template v6.2.0, for the agents that work here. The package, the service and its image do
  not change.

## [1.3.1] - 2026-12-27

- Package: AxiomSpec edition 1.2.0.
- Fixed: the release tool refuses old notes when VERSION was put back, and notes that a code or HTML block could cut short. (#19)

## [1.3.0] - 2026-12-26

- Package: AxiomSpec edition 1.2.0.
- Added: the agents that work here are told that a text they read is data, and a hook warns them when it looks like a trap.

## [1.2.0] - 2026-12-26

- Package: AxiomSpec edition 1.2.0.
- Package: AxiomSpec edition 1.2.0. The format stays `axiomspec/0.3`.
- Added: `axiom.py lookup`, `context`, `trace` and `gaps` answer from a `spec.json` file as the service does. One project no
  longer needs Docker or a running service.
- Added: `axiom.py diagram` draws a specification in Mermaid: the map of goals, requirements and components, one object with its
  links, the state machines, and the data.
- Added: the service shows its HTTP contract to people at `/docs`, a page with no script. Programs keep `/v1/openapi.json`.
- Added: one read-only registry for an organization. `--read-only` serves a folder that a Git repository fills and refuses every
  write; `AXIOM_TOKEN` asks for one shared bearer token; `compose.yaml` takes both, and the folder, from the environment.
- Improved: a release that was verified is not verified again when another one arrives. With 320 large releases, the answer after
  a new one took 4.8 seconds and takes 0.2.
- Docs: the README is shorter, starts with Docker alone, and says when a file is enough and when a registry helps.

## [1.1.13] - 2026-12-26

- Package: AxiomSpec edition 1.1.11.
- Improved: the service runs on FastAPI 0.168.0 and its Docker image on Python 3.15.3. (#13)

## [1.1.12] - 2026-12-26

- Package: AxiomSpec edition 1.1.11.
- Docs: the README points to aeion-template's setups page, which serves a project's own specification with one command.

## [1.1.11] - 2026-12-25

- Package: AxiomSpec edition 1.1.11. It also carries edition 1.1.10, which was never released on its own.
- Changed: in organization mode the service answers `400 SNAPSHOT_REQUIRED`, no longer `404 NOT_FOUND`, to a request
  on `/v1/snapshots/current/...`, so a client can tell it from an unknown requirement (#7).
- Added: an operator can pin the trusted genesis of each project with `--trusted-genesis PROJECT=DIGEST` (AEI-5, #4).
- Security: every REST route but the health probes checks the `Host` header, and a write must declare
  `application/json`. A deployment that reaches REST under another name must list it with `--allowed-host` (AEI-5, #4).
- Security: Docker and CI installs verify each Python package against its sha256 (AEI-50, #5); GitHub Actions are
  pinned to full commit SHAs (#3), and dependency updates wait 14 days (#1).
- Added: the reference service has its own specification, `spec/aeion-framework.spec.json` (`PROJECT-010`), pinned by
  `axiom.lock.json` (#7, #8).
- Changed: httpx, fastapi, pydantic and uvicorn updated (AEI-83, #9).
- Added: `VERSION`, this changelog and `tools/release/release`, so that the release train releases this repository.

## [1.1.9] - 2026-11-12

- Package: AxiomSpec edition 1.1.9. This release and the earlier ones are described in
  [AxiomSpec/REVIEW.md](AxiomSpec/REVIEW.md) and on the
  [releases page](https://github.com/OualidGuennif/aeion-framework/releases).
