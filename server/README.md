# Reference service

This FastAPI server implements the AxiomSpec [service interface](../AxiomSpec/docs/19_SERVICE_INTERFACE.md) over REST and MCP. Successful specification answers come from the package's reference operations; admission, body limits and healthchecks belong to the transport.

The [deployment guide](DEPLOYMENT.md) describes the Python 3.15 Docker image, Compose, worker processes,
bounded ingestion, healthchecks, durable publication, recovery and reproducible container/load tests.

Its contract is in [openapi.json](../AxiomSpec/api/openapi.json) and [mcp-tools.json](../AxiomSpec/api/mcp-tools.json), and it serves the first at `/v1/openapi.json`, and as a page for people at `/docs`.

## Run

With Python 3.14 or later, install the dependencies of the package and of the service:

```bash
python3 -m pip install -r AxiomSpec/qa/requirements-qa.txt -r server/requirements.txt
```

Start the service from the `server` directory with the interpreter you installed them for. From another directory, put `PYTHONPATH=server` in front of the command.

For one coding task, the service is read-only. `--snapshot` takes the `spec_sha256` of the graph index, and you can leave it out when the store holds a single release. Each path given to `--include` must exist, or the service will not start. `--exclude` leaves a path out of the scan, which you need when the repository holds other code that mentions `@req`, such as a copy of the AxiomSpec package.

```bash
python3 -m axiom_service --store ../AxiomSpec/examples/refund-ledger/spec.json --repo ../AxiomSpec --include examples/refund-ledger
```

For an organization, the service runs over a whole release store and also accepts uploads, approvals and candidates. It writes into the first store directory, so point it at a working copy and not at the package's examples:

```bash
cp -R ../AxiomSpec/examples /tmp/axiom-store
python3 -m axiom_service --store /tmp/axiom-store --mode organization
```

To serve a folder that something else fills, such as a Git checkout, add `--read-only`: see
[one registry for an organization](DEPLOYMENT.md#one-registry-for-an-organization).

In organization mode, list the held releases and use their digests for queries:

```bash
curl -s http://127.0.0.1:8787/v1/snapshots
```

For the sandbox example, `current` names its one pinned release:

```bash
curl -s http://127.0.0.1:8787/v1/snapshots/current/nodes/REQ-004
```

The MCP endpoint is `http://127.0.0.1:8787/mcp/` (Streamable HTTP, stateless). It takes POST only: any other method gets 405 with `Allow: POST`, so a GET cannot hold one of the `--max-inflight` slots with an empty event stream.

REST and MCP accept requests addressed to `127.0.0.1`, `localhost` or `[::1]` with a port. A request under another `Host` gets 421 with the code `INVALID_HOST`. If clients reach the service under another host name, add that name with `--allowed-host`, for example `--allowed-host host.openshell.internal:8787`; a name without a port matches only a `Host` without one, and `name:*` matches any port. The health probes `/health/live` and `/health/ready` answer under any `Host`.

Writes (`PUT /v1/releases/{digest}`, `PUT /v1/releases/{digest}/approvals` and `POST /v1/candidates`) send `Content-Type: application/json`, optionally with `charset=utf-8`. Any other media type gets 415 with the code `UNSUPPORTED_MEDIA_TYPE`, and the body is not parsed.

A genesis is approved by the keys it declares itself, so the store alone cannot say which genesis of a project to trust. Give the trusted one with `--trusted-genesis PROJECT=DIGEST`, once per project, using a digest received through a channel your organization trusts:

```bash
python3 -m axiom_service --store /tmp/axiom-store --mode organization \
  --trusted-genesis PROJECT-001=c4f5ecc220b313ae53b7cdd6f28862dfefb8e7722d430024eacc05bf84d037da
```

Then every other genesis of that project fails with `UNTRUSTED_GENESIS`, and the accepted head comes from the pinned chain. Without a pin, `getProject` reports the genesis as unpinned, and a project that holds two geneses has no accepted head (`MULTIPLE_GENESIS`). A malformed pin stops the service at start. In sandbox mode, a pin for the project of the snapshot requires the pinned genesis to be held and the snapshot's chain to verify (`pass`), or the service does not start.

For clients sending an Origin header through an HTTPS gateway, explicitly add the origin too:
`--allowed-host spec.example.com --allowed-origin https://spec.example.com`. Repeat `--allowed-origin`
for each permitted origin. Host and Origin checks remain enabled, independently of proxy-header trust.

## How it works

| File | Role |
|---|---|
| `axiom_service/service.py` | Every operation of the contract as one method over a release store |
| `axiom_service/app.py` | The HTTP routes, caching headers and problem documents |
| `axiom_service/mcp_tools.py` | The MCP tools, built from `mcp-tools.json` |
| `tests/test_service.py` | Each operation over HTTP, MCP and a listening port, validated against the contract |

Files are the only durable state; in-memory views are disposable, and content-named files are never rewritten.

In organization mode each accepted upload becomes its own file in the first store directory: a release as `<digest>.json` in canonical form with `format` first, or as `<digest>.parts/` when it exceeds one megabyte, and approvals as `<release digest>.approvals.<digest of the approvals>.json`. A file is staged under a name that starts with `.incoming-` and published whole; a file that already holds the same bytes is left alone, so a repeated upload changes nothing.

An organization request that reads inventories, approvals or verdicts, or writes files, refreshes the store. A pinned read whose source files are unchanged checks those files instead of listing unrelated releases; a missing digest triggers discovery. Several processes on one shared POSIX directory therefore converge on the same files. A request body is limited to one megabyte and a receive deadline before REST or MCP parses it. Excess work returns 503 with bounded client retries, and an accepted release must be readable back.

In sandbox mode with `--repo`, the annotations are read again when a scanned file changes. If that scan cannot complete, code-dependent reads return `CODE_UNAVAILABLE` (503) until it recovers. A context query reads only the release and never looks at the code. Answers that depend on the code carry an ETag and `no-cache`; answers that depend on the release alone are immutable; a service with a token marks every answer `no-store`. Context, trace and gap pages include their omissions within the requested byte budget. A lookup over 32,768 UTF-8 bytes returns `RESPONSE_TOO_LARGE` (422).

A release verdict also checks its baseline chain. A successor of a failed release cannot become the accepted head, even when signatures under that failed release's new policy verify locally. Invalid reference graphs are reported as failed releases and do not prevent verdicts on unrelated releases.

## Limits

The service knows no users and has no access policy; `AXIOM_TOKEN` in its environment only adds one shared bearer token. Put it behind your gateway, or on a host that only the sandbox can reach. The `Host` check and the JSON media type of writes are not authentication.

The [container qualification](DEPLOYMENT.md#reproduce-the-container-qualification) exercises local concurrency,
saturation and recovery. It does not establish a large-fleet capacity SLO or qualify a real sandbox.
The [sandbox playbook](../playbooks/03_AGENT_IN_A_SANDBOX.md) gives a policy for one and says what was tried.

Each worker holds the store in memory and handles one operation at a time, with a bounded lock wait.
Scale pinned reads with replicas and keep ingestion stores bounded. Increasing workers multiplies memory.
