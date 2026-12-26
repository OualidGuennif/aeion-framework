"""Check the Host and the token, then bound admission and request bodies, before REST or MCP parses untrusted input."""
import hmac
import json
import threading

import anyio
from starlette.responses import Response

from .service import MAX_BODY_BYTES, QueryError

TITLES = {400: 'Invalid request', 401: 'Unauthorized', 404: 'Not found', 405: 'Method not allowed', 408: 'Request timeout', 409: 'Conflict',
          413: 'Body too large', 415: 'Unsupported media type', 421: 'Misdirected request', 422: 'Invalid document',
          500: 'Internal error', 503: 'Service unavailable'}
PROBES = ('/health/live', '/health/ready')


def problem(error):
    body = dict(type='about:blank', title=TITLES.get(error.status, 'Error'), status=error.status,
                code=error.code, detail=str(error))
    headers = {'Cache-Control': 'no-store'}
    if error.status == 503:
        headers['Retry-After'] = '1'
    if error.status == 401:
        headers['WWW-Authenticate'] = 'Bearer'
    return Response(json.dumps(body), status_code=error.status, media_type='application/problem+json', headers=headers)


def host_allowed(host, allowed):
    """An exact `host[:port]` entry, or a `base:*` entry for `base` with any port: the matching of the MCP transport."""
    base, _, port = host.rpartition(':')
    return any(host == entry or (entry.endswith(':*') and base == entry[:-2] and port.isdigit() and port.isascii())
               for entry in allowed)


class HostCheck:
    """Answer only under a Host the service was told to expect, on every route but the health probes.

    Probes are exempt: an orchestrator may address a container by its pod address. Outermost, so a request
    under another Host takes no admission slot and has no body read.
    """

    def __init__(self, app, allowed_hosts):
        self.app, self.allowed = app, tuple(allowed_hosts)

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or (scope['method'] == 'GET' and scope['path'] in PROBES):
            return await self.app(scope, receive, send)
        hosts = [value for name, value in scope['headers'] if name.lower() == b'host']
        if len(hosts) != 1 or not host_allowed(hosts[0].decode('latin-1'), self.allowed):
            error = QueryError('INVALID_HOST', 'This service does not answer under that Host; add it with --allowed-host.', 421)
            return await problem(error)(scope, receive, send)
        return await self.app(scope, receive, send)


class TokenCheck:
    """One shared bearer token for every route but the health probes. It says who may reach the service, not what each may see."""

    def __init__(self, app, token):
        self.app, self.expected = app, b'Bearer ' + token.encode('ascii')

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or (scope['method'] == 'GET' and scope['path'] in PROBES):
            return await self.app(scope, receive, send)
        given = [value for name, value in scope['headers'] if name.lower() == b'authorization']
        if len(given) != 1 or not hmac.compare_digest(given[0], self.expected):
            error = QueryError('UNAUTHORIZED', 'This service needs its bearer token.', 401)
            return await problem(error)(scope, receive, send)
        return await self.app(scope, receive, send)


class RequestLimits:
    """A fail-fast per-process gate. No unbounded admission queue or background work after rejection."""

    def __init__(self, app, max_inflight=32, body_timeout=15):
        if max_inflight < 1 or body_timeout <= 0:
            raise ValueError('max_inflight and body_timeout must be positive')
        self.app, self.body_timeout = app, body_timeout
        self.slots = threading.BoundedSemaphore(max_inflight)

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or (scope['method'] == 'GET' and scope['path'] in PROBES):
            return await self.app(scope, receive, send)

        async def reject(error):
            return await problem(error)(scope, receive, send)

        if not self.slots.acquire(blocking=False):
            return await reject(QueryError('OVERLOADED', 'This worker is at capacity; retry with backoff.', 503))
        try:
            lengths = [value for name, value in scope['headers'] if name.lower() == b'content-length']
            if lengths:
                if len(lengths) != 1 or not lengths[0] or not all(48 <= byte <= 57 for byte in lengths[0]):
                    return await reject(QueryError('INVALID_PARAMETER', 'Content-Length must be one non-negative integer.'))
                normalized = lengths[0].lstrip(b'0') or b'0'
                if len(normalized) > 9 or int(normalized) > MAX_BODY_BYTES:
                    return await reject(QueryError('PAYLOAD_TOO_LARGE', f'A body is at most {MAX_BODY_BYTES} bytes.', 413))
            raw = bytearray()
            try:
                with anyio.fail_after(self.body_timeout):
                    while True:
                        message = await receive()
                        if message['type'] == 'http.disconnect':
                            return
                        chunk = message.get('body', b'')
                        if len(raw) + len(chunk) > MAX_BODY_BYTES:
                            return await reject(QueryError('PAYLOAD_TOO_LARGE', f'A body is at most {MAX_BODY_BYTES} bytes.', 413))
                        raw.extend(chunk)
                        if not message.get('more_body', False):
                            break
            except TimeoutError:
                return await reject(QueryError('BODY_TIMEOUT', 'The request body did not arrive in time.', 408))
            body, delivered = bytes(raw), False

            async def buffered_receive():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return dict(type='http.request', body=body, more_body=False)
                return await receive()

            return await self.app(scope, buffered_receive, send)
        finally:
            self.slots.release()
