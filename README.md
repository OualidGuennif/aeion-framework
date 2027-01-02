# Æion Framework

[![qa](https://github.com/OualidGuennif/aeion-framework/actions/workflows/qa.yml/badge.svg)](https://github.com/OualidGuennif/aeion-framework/actions/workflows/qa.yml)
[![release](https://img.shields.io/github/v/release/OualidGuennif/aeion-framework)](https://github.com/OualidGuennif/aeion-framework/releases)
![format](https://img.shields.io/badge/format-axiomspec%2F0.3-6f42c1)
![python](https://img.shields.io/badge/python-3.14%2B-3776ab)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Write down what a product must do in one file that a program can check, and that a coding agent cannot misread.**

A prompt or a design document is prose: nothing checks it, and nobody can say which sentence a test proves. AxiomSpec keeps the
same content in one `spec.json`:

- 📚 **One vocabulary.** Each domain term is defined once, with its unit and its context.
- 🔗 **Everything has an ID.** Goals, requirements, constraints, scenarios and tests link to each other.
- ✅ **Pass, fail or unknown.** A program checks the links, and unknown never counts as a pass.
- 🔍 **Versions you can compare.** Two releases give the exact list of what changed, who must approve it, and who it affects.

```python
# @req REQ-004
def authorize(principal, request_tenant, resource_tenant):
```

An agent that opens this code gets the exact text of `REQ-004`, not the whole specification.

## Start

**Write your rules as sentences**, in a file `rules.md`:

```markdown
# Shop

- A paid order is never deleted. The accounts need it for ten years.
- The discounts of one order never add up to more than 30 percent.
```

`axiom new rules.md > spec.json` makes the specification: one requirement for each rule, `REQ-001`, `REQ-002`. Run it once: `>` replaces
a file that exists. Then write the ID beside the code that holds the rule, as in `@req REQ-001`. The `axiom` command is below.

**To build a project with an agent**, use [aeion-template](https://github.com/OualidGuennif/aeion-template): it reads your
`spec/spec.json` with nothing to run. **To have it all**, with a documentation site and a chat, use
[aeion-core](https://github.com/OualidGuennif/aeion-core): one command.

**To get the `axiom` command**, with only Docker, and try it on the example:

```bash
docker build -t aeion-framework:1.3.1 .
alias axiom='docker run --rm -v "$PWD:/work:ro" -w /work --entrypoint python aeion-framework:1.3.1 /app/AxiomSpec/axiom.py'

axiom check   AxiomSpec/examples/refund-ledger/spec.json                    # is it valid?
axiom lookup  AxiomSpec/examples/refund-ledger/spec.json REQ-004            # what does one requirement say?
axiom context AxiomSpec/examples/refund-ledger/spec.json REQ-004 --scope change   # what does a change to it touch?
axiom diagram AxiomSpec/examples/refund-ledger/spec.json --view states      # a picture, in Mermaid
```

Or with Python 3.14 or later: `pip install -r AxiomSpec/qa/requirements-qa.txt` in a virtual environment, then
`python AxiomSpec/axiom.py check …`. The example is a fictional
[refund ledger](AxiomSpec/docs/13_REFUND_LEDGER_WALKTHROUGH.md) with two signed releases and executed tests.

## How it works

```mermaid
flowchart LR
  idea["Idea, examples<br/>and decisions"] --> spec[("spec.json")] --> checks{{"Checks<br/>pass · fail · unknown"}} --> release["Release<br/>version · fingerprint · approvals"]
  release --> agent["Agent reads<br/>one requirement at a time"] --> code["Code and tests<br/>with their IDs"] --> evidence["Executed tests<br/>as evidence"]
  evidence -. "next release" .-> spec

  classDef source fill:#ede9fe,stroke:#6f42c1,color:#1e1b4b
  classDef gate fill:#fef3c7,stroke:#b45309,color:#451a03
  classDef proof fill:#dcfce7,stroke:#15803d,color:#052e16
  class spec source
  class checks,release gate
  class evidence proof
```

There is no database and no clock: files go in, and the same files always give the same answer. A missing file makes it unknown.

## File, or service?

| You have | Use |
| --- | --- |
| One project | The file. `axiom.py` and aeion-template read it, nothing runs |
| Many programs and teams | [One registry](server/DEPLOYMENT.md#one-registry-for-an-organization): a single container that serves your Git folder of specifications |
| An agent in a sandbox, or an MCP client | The [service](server/README.md), over HTTP and MCP |

The registry, on a folder with one subfolder per program:

```bash
AXIOM_STORE=./specs AXIOM_READ_ONLY=1 docker compose up -d --build     # http://127.0.0.1:8787, its contract at /docs
```

Each team then takes the program it builds with `tools/framework/spec pull PROJECT-010` and commits it. The registry can be
away: nobody waits for it.

## What is here

| Path | Content |
| --- | --- |
| [`AxiomSpec/`](AxiomSpec/README.md) | The package, edition 1.3.1: the format, its schemas, the `axiom.py` command, the example and the full documentation |
| [`server/`](server/README.md) | The HTTP and MCP service, its Docker image and its [deployment guide](server/DEPLOYMENT.md) |
| [`playbooks/`](playbooks/01_NEW_PROJECT_AXIOMSPEC.md) | Procedures for an agent: [a new project](playbooks/01_NEW_PROJECT_AXIOMSPEC.md), [an existing one](playbooks/02_EXISTING_PROJECT_NVIDIA_TO_AXIOMSPEC.md), [an agent in a sandbox](playbooks/03_AGENT_IN_A_SANDBOX.md) |
| [`spec/`](spec/aeion-framework.spec.json) | The specification of the service itself, in its own format |

To compare two releases or verify a folder of them: `axiom compare OLD.json NEW.json` and `axiom verify-store FOLDER`. All
commands are in the [package guide](AxiomSpec/README.md#commands).

## Contribute

```bash
python3 -m venv .venv && .venv/bin/pip install -r AxiomSpec/qa/requirements-qa.txt -r server/requirements.txt
(cd AxiomSpec && ../.venv/bin/python qa/run_checks.py)          # the package; it rewrites its receipts
.venv/bin/python -m unittest discover -s server/tests           # the service
.venv/bin/python tools/check_repo.py                            # the guides
```

CI runs them on Python 3.14 and 3.15 and qualifies the Docker image. [Changelog](CHANGELOG.md) ·
[Security](SECURITY.md) · [MIT license](LICENSE)
