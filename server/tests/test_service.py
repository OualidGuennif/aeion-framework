"""The reference service against its contract (AxiomSpec/api/openapi.json).

Each answer is validated against the schema the contract names and compared with the reference query it
transports, so the HTTP routes and the MCP tools cannot add or lose anything. The store is a temporary copy
of the examples; the keys are the fictional ones of the package.
"""
import asyncio
import copy
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))
from axiom_service.app import create_app  # noqa: E402
from axiom_service import mcp_tools  # noqa: E402
from axiom_service.service import PACKAGE, Service  # noqa: E402

import approvals  # noqa: E402
import fictional_keys as fk  # noqa: E402
import graph_index  # noqa: E402
import spec_parts  # noqa: E402
import queries  # noqa: E402
import release_diff  # noqa: E402
import release_store  # noqa: E402
from check_package import canonical, digest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import httpx  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402
from mcp import Client  # noqa: E402
import uvicorn  # noqa: E402

LEDGER = PACKAGE / 'examples/refund-ledger'
CONTRACT = json.loads((PACKAGE / 'api/openapi.json').read_text())
APP = 'examples/refund-ledger/app/ledger.py'
PASSKEYS = [('ACTOR-001', 'KEY-001'), ('ACTOR-003', 'KEY-002')]
LOCAL = 'http://127.0.0.1:8787'  # a Host the service accepts; the test client's default `testserver` is not one
JSON = {'Content-Type': 'application/json'}
load = lambda path: json.loads(Path(path).read_text())


def valid(name, body):
    queries.contract_validator(name).validate(body)
    return body


class Case(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='axiomspec-service-')
        self.store = Path(self.directory.name) / 'store'
        shutil.copytree(PACKAGE / 'examples', self.store, ignore=shutil.ignore_patterns('app', 'tests', 'axiom-graph.json'))
        self.spec, self.base = load(LEDGER / 'spec.json'), load(LEDGER / 'releases/1.0.0.json')
        self.identity = load(PACKAGE / 'examples/identity-adapter/spec.json')
        self.head, self.first, self.provider = (digest(canonical(d)) for d in (self.spec, self.base, self.identity))
        self.addCleanup(self.directory.cleanup)

    def sandbox(self):
        return Service([self.store], snapshot=self.head, repository=PACKAGE, include=['examples/refund-ledger'])

    def client(self, service, **options):
        client = TestClient(create_app(service, **options), base_url=LOCAL)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        return client

    def successor(self, baseline, version, nid='REQ-010'):
        spec = copy.deepcopy(baseline)
        spec['release'] = dict(version=version, compatibility=[], previous=dict(version=baseline['release']['version'],
                                                                              spec_sha256=digest(canonical(baseline))))
        node = next(n for n in spec['nodes'] if n['id'] == nid)
        node['title'] += ' (reworded)'
        node['revision'] += 1
        return spec


class Sandbox(Case):
    def setUp(self):
        super().setUp()
        self.service = self.sandbox()
        self.http = self.client(self.service)
        self.snapshot = queries.Snapshot(self.spec, self.service.snapshot('current').annotations, PACKAGE)

    def get(self, path, status=200, **headers):
        response = self.http.get(path, headers=headers)
        self.assertEqual(response.status_code, status, response.text[:300])
        return response

    def test_it_serves_exactly_one_snapshot(self):
        body = valid('SnapshotList', self.get('/v1/snapshots').json())
        self.assertEqual(body, dict(mode='sandbox', snapshots=[dict(project_id='PROJECT-001', version='1.1.0', spec_sha256=self.head)]))
        for other in (self.first, self.provider, 'f' * 64):
            problem = valid('Problem', self.get(f'/v1/snapshots/{other}/nodes/REQ-004', 404).json())
            self.assertEqual(problem['code'], 'NOT_FOUND')
        with self.assertRaisesRegex(ValueError, 'one snapshot'):
            Service([self.store])
        with self.assertRaisesRegex(ValueError, 'not in the store'):
            Service([self.store], snapshot='0' * 64)
        self.assertEqual(Service([LEDGER / 'spec.json']).only, self.head)

    def test_only_the_read_operations_exist_and_only_as_get(self):
        for path, item in CONTRACT['paths'].items():
            concrete = path.replace('{digest}', self.head).replace('{id}', 'REQ-004').replace('{project_id}', 'PROJECT-001')
            for method, operation in item.items():
                response = self.http.request(method.upper(), concrete, json={})
                if 'sandbox' in operation['x-axiom-modes']:
                    self.assertNotIn(response.status_code, (404, 405), path)
                else:
                    self.assertIn(response.status_code, (404, 405), path)
            if 'get' in item and 'sandbox' in item['get']['x-axiom-modes']:
                for method in ('POST', 'PUT', 'PATCH', 'DELETE'):
                    self.assertEqual(self.http.request(method, concrete, json={}).status_code, 405, path)
        self.assertEqual(self.get('/v1/openapi.json').json(), CONTRACT)

    def test_the_contract_has_a_page_for_people_that_loads_nothing(self):
        page = self.get('/docs')
        self.assertEqual((page.status_code, page.headers['content-type']), (200, 'text/html; charset=utf-8'))
        for path, item in CONTRACT['paths'].items():
            for method in set(item) & {'get', 'put', 'post'}:
                self.assertIn(f'<code>{method.upper()} {path}</code>', page.text)
        self.assertNotIn('<script', page.text)
        self.assertNotIn('http', page.text.replace('HTTP', ''))
        self.assertEqual(self.http.get('/docs', headers={'Host': 'evil.example'}).status_code, 421)

    def test_every_read_answers_what_the_reference_query_answers(self):
        base = f'/v1/snapshots/{self.head}'
        self.assertEqual(valid('GraphIndex', self.get(base + '/index').json()), self.snapshot.graph)
        self.assertEqual(self.get(base + '/index').json(), load(LEDGER / 'axiom-graph.json'))
        for detail in ('brief', 'full'):
            self.assertEqual(valid('NodeView', self.get(f'{base}/nodes/REQ-007?detail={detail}').json()),
                             queries.lookup(self.snapshot, 'REQ-007', detail))
        self.assertEqual(valid('ContextPage', self.get(base + '/context?ids=REQ-007').json()), queries.context(self.snapshot, ['REQ-007']))
        self.assertEqual(valid('ContextPage', self.get(base + '/context?ids=REQ-005,REQ-004&scope=change&budget_bytes=8192').json()),
                         queries.context(self.snapshot, ['REQ-004', 'REQ-005'], 'change', 8192))
        self.assertEqual(valid('TracePage', self.get(f'{base}/trace?path={APP}&symbol=Ledger.reserve').json()),
                         queries.trace(self.snapshot, path=APP, symbol='Ledger.reserve'))
        self.assertEqual(valid('TracePage', self.get(base + '/trace?id=REQ-004').json()), queries.trace(self.snapshot, object_id='REQ-004'))
        for phase in ('design', 'implementation'):
            self.assertEqual(valid('GapsPage', self.get(f'{base}/gaps?phase={phase}').json()), queries.gaps(self.snapshot, phase))

    def test_pages_follow_their_cursor_over_http(self):
        path = f'/v1/snapshots/current/context?ids=REQ-004&scope=change'
        page, seen = self.get(path).json(), []
        while True:
            self.assertLessEqual(len(self.get(path).content), 32768)
            seen += [item['id'] for item in page['items']]
            if page['next_cursor'] is None:
                break
            page = valid('ContextPage', self.get(f"{path}&cursor={page['next_cursor']}").json())
        self.assertEqual((len(seen), len(set(seen)), page['complete']), (page['total_visible_count'], len(seen), True))

    def test_an_answer_is_cacheable_forever_only_when_the_digest_covers_all_it_reads(self):
        forever = 'public, max-age=31536000, immutable'
        named = self.get(f'/v1/snapshots/{self.head}/nodes/REQ-004')
        alias = self.get('/v1/snapshots/current/nodes/REQ-004')
        self.assertEqual(named.json(), alias.json())
        # This service reads the code beside the release, which the digest does not cover: lookup is revalidated.
        self.assertEqual((named.headers['cache-control'], alias.headers['cache-control']), ('no-cache', 'no-cache'))
        self.assertEqual(named.headers['etag'], alias.headers['etag'])
        for path in ('/index', '/trace?id=REQ-004', '/gaps?phase=implementation'):
            self.assertEqual(self.get(f'/v1/snapshots/{self.head}{path}').headers['cache-control'], 'no-cache', path)
        # The context of a requirement is a function of the release alone.
        self.assertEqual(self.get(f'/v1/snapshots/{self.head}/context?ids=REQ-004').headers['cache-control'], forever)
        self.assertEqual(self.get('/v1/snapshots/current/context?ids=REQ-004').headers['cache-control'], 'no-cache')
        without_code = self.client(Service([self.store], snapshot=self.head))
        for path in ('/nodes/REQ-004', '/index', '/trace?id=REQ-004', '/gaps'):
            self.assertEqual(without_code.get(f'/v1/snapshots/{self.head}{path}').headers['cache-control'], forever, path)
        again = self.get(f'/v1/snapshots/{self.head}/nodes/REQ-004', 304, **{'If-None-Match': named.headers['etag']})
        self.assertEqual(again.content, b'')
        self.get(f'/v1/snapshots/{self.head}/nodes/REQ-004', 200, **{'If-None-Match': '"something-else"'})
        self.assertEqual(named.headers['content-type'], 'application/json')

    def test_errors_are_problem_documents_with_a_code(self):
        base = '/v1/snapshots/current'
        cursor = self.get(base + '/context?ids=REQ-004&scope=change').json()['next_cursor']
        for path, status, code in [
                (base + '/nodes/REQ-999', 404, 'NOT_FOUND'), (base + '/nodes/REQ-004?detail=all', 400, 'INVALID_PARAMETER'),
                (base + '/context', 400, 'INVALID_PARAMETER'), (base + '/context?ids=REQ-004&scope=wide', 400, 'INVALID_PARAMETER'),
                (base + '/context?ids=REQ-004&budget_bytes=many', 400, 'INVALID_PARAMETER'),
                (base + '/context?ids=REQ-004&budget_bytes=12', 400, 'INVALID_PARAMETER'),
                (base + f'/context?ids=REQ-005&scope=change&cursor={cursor}', 400, 'INVALID_CURSOR'),
                (base + '/context?ids=REQ-999', 404, 'NOT_FOUND'), (base + '/trace', 400, 'INVALID_PARAMETER'),
                (base + '/trace?id=REQ-004&path=x.py', 400, 'INVALID_PARAMETER'), (base + '/gaps?phase=release', 400, 'INVALID_PARAMETER')]:
            response = self.get(path, status)
            self.assertEqual(response.headers['content-type'], 'application/problem+json')
            problem = valid('Problem', response.json())
            self.assertEqual((problem['status'], problem['code']), (status, code), path)
        # A write the sandbox does not serve, or a method a path does not take, was FastAPI's {"detail": ...}.
        for method, path, status, code in [('PUT', '/v1/releases/' + self.head, 404, 'NOT_FOUND'),
                                           ('POST', base + '/index', 405, 'METHOD_NOT_ALLOWED')]:
            response = self.http.request(method, path)
            self.assertEqual((response.status_code, response.headers['content-type']), (status, 'application/problem+json'))
            self.assertEqual(valid('Problem', response.json())['code'], code)
        self.assertEqual(self.http.post(base + '/index').headers['allow'], 'GET')

    def test_the_service_never_writes(self):
        before = sorted(p.name for p in self.store.rglob('*'))
        with self.assertRaises(queries.QueryError) as raised:
            self.service.call('propose', baseline=self.head, version='1.1.1', operations=[dict(op='retire', id='CON-006')])
        self.assertEqual(raised.exception.code, 'READ_ONLY')
        self.assertEqual(sorted(p.name for p in self.store.rglob('*')), before)


class Registry(Case):
    """An organization store that something else fills, such as a checkout of a Git repository."""

    def test_a_store_it_may_not_write_is_served_and_never_written(self):
        files = lambda: {path: path.read_bytes() for path in self.store.rglob('*') if path.is_file()}
        before, head = files(), digest(canonical(self.spec))
        for path in [self.store, *self.store.rglob('*')]:
            path.chmod(0o555 if path.is_dir() else 0o444)
        self.addCleanup(lambda: [path.chmod(0o755) for path in [self.store, *self.store.rglob('*')] if path.is_dir()])
        self.assertEqual(self.client(Service([self.store], 'organization')).get('/health/ready').status_code, 503)
        http = self.client(Service([self.store], 'organization', read_only=True))
        self.assertEqual(http.get('/health/ready').json()['mode'], 'organization')
        self.assertEqual(http.get('/v1/projects/' + self.spec['project']['id']).json()['accepted_head']['spec_sha256'], head)
        self.assertEqual(http.get('/v1/releases/' + head).json(), self.spec)
        for answer in (http.put('/v1/releases/' + head, json=self.spec),
                       http.put(f'/v1/releases/{head}/approvals', json=load(LEDGER / 'approvals.json')),
                       http.post('/v1/candidates', json=dict(baseline=head, version='9.0.0', operations=[dict(op='retire', id='CON-006')]))):
            self.assertEqual((answer.status_code, valid('Problem', answer.json())['code']), (404, 'READ_ONLY'))
        self.assertEqual(files(), before)

    def test_a_release_added_to_the_folder_is_served_without_a_restart(self):
        service = Service([self.store], 'organization', read_only=True)
        http, project = self.client(service), '/v1/projects/' + self.spec['project']['id']
        self.assertEqual(http.get(project).json()['head']['version'], self.spec['release']['version'])
        with mock.patch.object(release_store, 'reference_errors', wraps=release_store.reference_errors) as read, \
                mock.patch.object(release_diff, 'compare', wraps=release_diff.compare) as compared:
            (self.store / 'next.json').write_text(json.dumps(self.successor(self.spec, '1.1.1')))
            answer = http.get(project).json()
        self.assertEqual((answer['head']['version'], answer['accepted_head']['version']), ('1.1.1', '1.1.1'))
        # What was verified before is not verified again: a store of a thousand releases took ten seconds after each new one.
        self.assertEqual((read.call_count, compared.call_count), (1, 1))

    def test_a_token_guards_every_route_but_the_probes(self):
        token = 'fictional-token-0123456789'
        service = Service([self.store], 'organization')
        http = self.client(service, token=token)
        self.assertEqual([http.get('/health/' + probe).status_code for probe in ('live', 'ready')], [200, 200])
        for path in ('/v1/snapshots', '/v1/openapi.json', '/docs', '/mcp/', '/nothing'):
            for headers in ({}, {'Authorization': 'Bearer ' + token[:-1]}, {'Authorization': token}, {'Authorization': 'Basic ' + token}):
                refused = http.get(path, headers=headers)
                self.assertEqual((refused.status_code, valid('Problem', refused.json())['code'], refused.headers['www-authenticate']),
                                 (401, 'UNAUTHORIZED', 'Bearer'), path)
        self.assertEqual(http.put('/v1/releases/' + 'a' * 64, content=b'{', headers=JSON).status_code, 401)
        self.assertEqual(http.get('/v1/snapshots', headers={'Authorization': 'Bearer ' + token}).status_code, 200)
        self.assertEqual(http.get('/v1/snapshots', headers={'Host': 'evil.example', 'Authorization': 'Bearer ' + token}).status_code, 421)
        for weak in ('short', 'é' * 20):
            with self.assertRaises(ValueError):
                create_app(service, token=weak)
        self.assertEqual(self.client(service, token='').get('/v1/snapshots').status_code, 200)

    def test_no_cache_keeps_an_answer_that_needed_the_token(self):
        # RFC 9111, 3.5: `public` lets a shared cache store the answer to an authorized request and give it to anyone.
        token = 'fictional-token-0123456789'
        service = Service([self.store], 'organization', read_only=True)
        guarded, open_to_all = self.client(service, token=token), self.client(service)
        authorized = {'Authorization': 'Bearer ' + token}
        for path in (f'/v1/releases/{self.head}', f'/v1/snapshots/{self.head}/index', f'/v1/snapshots/{self.head}/context?ids=REQ-004'):
            answer, public = guarded.get(path, headers=authorized), open_to_all.get(path)
            self.assertEqual((answer.status_code, answer.headers['cache-control']), (200, 'no-store'), path)
            self.assertEqual((public.status_code, public.headers['cache-control']), (200, 'public, max-age=31536000, immutable'), path)
            self.assertEqual(answer.headers['etag'], public.headers['etag'])
            again = guarded.get(path, headers=authorized | {'If-None-Match': answer.headers['etag']})
            self.assertEqual((again.status_code, again.content, again.headers['cache-control']), (304, b'', 'no-store'), path)
        project = '/v1/projects/' + self.spec['project']['id']
        self.assertEqual(guarded.get(project, headers=authorized).headers['cache-control'], 'no-store')
        self.assertEqual(open_to_all.get(project).headers['cache-control'], 'no-cache')


class Organization(Case):
    def setUp(self):
        super().setUp()
        self.service = Service([self.store], 'organization')
        self.http = self.client(self.service)

    def get(self, path, status=200):
        response = self.http.get(path)
        self.assertEqual(response.status_code, status, response.text[:300])
        return response.json()

    def test_every_operation_of_the_contract_has_a_route(self):
        for path, item in CONTRACT['paths'].items():
            concrete = (path.replace('{digest}', self.head).replace('{id}', 'REQ-004').replace('{project_id}', 'PROJECT-001'))
            for method in item:
                response = self.http.request(method.upper(), concrete, json={})
                self.assertNotEqual(response.status_code, 405, path)
                self.assertFalse(response.status_code == 404 and 'Not Found' in response.text and 'code' not in response.text, path)

    def test_releases_projects_and_verdicts(self):
        listed = valid('SnapshotList', self.get('/v1/snapshots'))
        self.assertEqual([(s['project_id'], s['version']) for s in listed['snapshots']],
                         [('PROJECT-001', '1.0.0'), ('PROJECT-001', '1.1.0'), ('PROJECT-002', '1.0.0')])
        project = valid('Project', self.get('/v1/projects/PROJECT-001'))
        self.assertEqual(project, dict(project_id='PROJECT-001', head=dict(version='1.1.0', spec_sha256=self.head),
                                       accepted_head=dict(version='1.1.0', spec_sha256=self.head),
                                       genesis=dict(spec_sha256=self.first, pinned=False), tied_heads=[], orphaned_heads=[],
                                       releases=[dict(version='1.0.0', spec_sha256=self.first, status='pass'),
                                                 dict(version='1.1.0', spec_sha256=self.head, status='pass')]))
        self.assertEqual(valid('Release', self.get(f'/v1/releases/{self.head}')), self.spec)
        self.assertEqual(valid('Approvals', self.get(f'/v1/releases/{self.head}/approvals')), load(LEDGER / 'approvals.json'))
        verdict = valid('Verdict', self.get(f'/v1/releases/{self.head}/verdict'))
        self.assertEqual((verdict['status'], verdict['link'], verdict['comparison'], verdict['approvals'], verdict['errors']),
                         ('pass', 'present', 'pass', 'pass', []))
        self.assertEqual(verdict['imports'], [dict(id='IMP-001', project_id='PROJECT-002', version='1.0.0', state='resolved')])
        self.assertEqual(valid('Problem', self.get('/v1/projects/PROJECT-777', 404))['code'], 'NOT_FOUND')
        self.assertEqual(valid('Problem', self.get(f"/v1/releases/{'e' * 64}", 404))['code'], 'NOT_FOUND')
        # Any release of the store can be read as a snapshot here, by digest only.
        self.assertEqual(self.get(f'/v1/snapshots/{self.provider}/nodes/REQ-001')['requirement']['risk'], 'critical')
        self.assertEqual(self.get(f'/v1/snapshots/{self.provider}/nodes/REQ-404', 404)['code'], 'NOT_FOUND')
        self.assertEqual(valid('Problem', self.get('/v1/snapshots/current/nodes/REQ-001', 400))['code'], 'SNAPSHOT_REQUIRED')

    def test_compare_impact_and_statement(self):
        comparison = valid('Comparison', self.get(f'/v1/compare?baseline={self.first}&candidate={self.head}'))
        self.assertEqual(comparison, release_diff.compare(self.base, self.spec))
        self.assertEqual(self.get(f'/v1/compare?baseline={self.first}', 400)['code'], 'INVALID_PARAMETER')
        candidate = copy.deepcopy(self.identity)
        candidate['release'] = dict(version='2.0.0', compatibility=[], previous=dict(version='1.0.0', spec_sha256=self.provider))
        requirement = next(n for n in candidate['nodes'] if n['id'] == 'REQ-001')
        requirement['data']['response'] = 'return a principal marked verified for any credential'
        requirement['revision'] += 1
        key = digest(canonical(candidate))
        self.assertEqual(self.http.put(f'/v1/releases/{key}', json=candidate).status_code, 200)
        impact = valid('Impact', self.get(f'/v1/impact?baseline={self.provider}&candidate={key}'))
        consumer, = impact['consumers']
        self.assertEqual((consumer['project_id'], consumer['requirements'], consumer['score']),
                         ('PROJECT-001', [dict(id='REQ-004', weight_minor=950, factor_percent=25)], '23.750'))
        statement = valid('Statement', self.get(f'/v1/releases/{self.head}/statement?actor=ACTOR-001&key=KEY-001'))
        message = approvals.statement(self.spec, 'ACTOR-001', 'KEY-001', 'device_passkey')
        self.assertEqual(statement, dict(statement=message.decode(), sha256=digest(message), webauthn_challenge=approvals.challenge(message)))
        self.assertEqual(self.get(f'/v1/releases/{self.head}/statement?actor=ACTOR-001&key=KEY-404', 404)['code'], 'NOT_FOUND')
        self.assertEqual(self.get(f'/v1/releases/{self.head}/statement?actor=ACTOR-001', 400)['code'], 'INVALID_PARAMETER')

    def test_a_release_is_uploaded_by_digest_and_a_repeat_changes_nothing(self):
        candidate = self.successor(self.spec, '1.1.1')
        key = digest(canonical(candidate))
        first = self.http.put(f'/v1/releases/{key}', json=candidate)
        self.assertEqual(first.status_code, 200)
        verdict = valid('Verdict', first.json())
        self.assertEqual((verdict['status'], verdict['link'], verdict['comparison'], verdict['approvals']), ('pass', 'present', 'pass', 'pass'))
        self.assertEqual(load(self.store / f'{key}.json'), candidate)
        files = sorted(p.name for p in self.store.rglob('*.json'))
        self.assertEqual(self.http.put(f'/v1/releases/{key}', json=candidate).json(), verdict)
        self.assertEqual(sorted(p.name for p in self.store.rglob('*.json')), files)
        self.assertEqual(self.get('/v1/projects/PROJECT-001')['head'], dict(version='1.1.1', spec_sha256=key))
        for digest_in_path, body, status, code in [(self.head, candidate, 409, 'DIGEST_MISMATCH'), ('1' * 64, {}, 409, 'DIGEST_MISMATCH')]:
            problem = self.http.put(f'/v1/releases/{digest_in_path}', json=body)
            self.assertEqual((problem.status_code, valid('Problem', problem.json())['code']), (status, code))
        shapeless = dict(format='axiomspec/0.3', nodes=[])
        problem = self.http.put(f'/v1/releases/{digest(canonical(shapeless))}', json=shapeless)
        self.assertEqual((problem.status_code, problem.json()['code']), (422, 'INVALID_DOCUMENT'))
        problem = self.http.put(f'/v1/releases/{key}', content=b'{not json', headers={'content-type': 'application/json'})
        self.assertEqual((problem.status_code, problem.json()['code']), (422, 'INVALID_DOCUMENT'))
        self.assertFalse(list(self.store.rglob('*.tmp')))

    def test_approvals_arrive_separately_and_merge_by_union(self):
        candidate = self.successor(self.spec, '1.1.1', 'REQ-004')  # critical: two approvers by passkey
        key = digest(canonical(candidate))
        self.assertEqual(self.http.put(f'/v1/releases/{key}', json=candidate).json()['approvals'], 'fail')
        halves = [fk.approvals_for(candidate, self.spec, [signer]) for signer in PASSKEYS]
        after_one = valid('Verdict', self.http.put(f'/v1/releases/{key}/approvals', json=halves[1]).json())
        self.assertEqual((after_one['status'], [e['code'] for e in after_one['errors']]), ('fail', ['INSUFFICIENT_APPROVALS']))
        after_two = self.http.put(f'/v1/releases/{key}/approvals', json=halves[0]).json()
        self.assertEqual((after_two['status'], after_two['approvals'], after_two['errors']), ('pass', 'pass', []))
        self.assertEqual(self.http.put(f'/v1/releases/{key}/approvals', json=halves[0]).json(), after_two)
        held = self.get(f'/v1/releases/{key}/approvals')
        self.assertEqual(held, approvals.merge(halves[0], halves[1]))
        # Each upload is its own file, named by its content: nothing is rewritten, and the store reads the union.
        written = sorted(self.store.glob(f'{key}.approvals.*.json'))
        self.assertEqual(sorted(len(load(file)['approvals']) for file in written), [1, 1])
        self.assertEqual(approvals.merge(load(written[0]), load(written[1])), held)
        wrong = self.http.put(f'/v1/releases/{self.head}/approvals', json=halves[0])
        self.assertEqual((wrong.status_code, wrong.json()['code']), (409, 'DIGEST_MISMATCH'))
        unknown = self.http.put(f"/v1/releases/{'2' * 64}/approvals", json=halves[0])
        self.assertEqual((unknown.status_code, unknown.json()['code']), (404, 'NOT_FOUND'))
        shapeless = self.http.put(f'/v1/releases/{key}/approvals', json=dict(format='axiomspec-approvals/0.1'))
        self.assertEqual((shapeless.status_code, shapeless.json()['code']), (422, 'INVALID_DOCUMENT'))

    def test_a_candidate_is_built_from_edits_and_always_has_the_same_digest(self):
        node = copy.deepcopy(next(n for n in self.spec['nodes'] if n['id'] == 'REQ-010'))
        node['title'] += ' (reworded)'
        request = dict(baseline=self.head, version='1.1.1', operations=[dict(op='put', section='nodes', item=node)])
        created = self.http.post('/v1/candidates', json=request)
        self.assertEqual(created.status_code, 201)
        result = valid('CandidateResult', created.json())
        self.assertEqual(created.headers['Location'], f"/v1/releases/{result['spec_sha256']}")
        self.get(created.headers['Location'])  # the Location names the release now held
        self.assertEqual(result, dict(queries.propose(self.spec, '1.1.1', request['operations']), held=True))
        self.assertEqual((result['status'], result['comparison']['required_step']), ('pass', 'patch'))
        self.assertEqual(self.http.post('/v1/candidates', json=request).json()['spec_sha256'], result['spec_sha256'])
        # A write always answers with its body; only a read may answer 304.
        repeated = self.http.post('/v1/candidates', json=request, headers={'If-None-Match': created.headers['ETag']})
        self.assertEqual((repeated.status_code, repeated.json()), (201, created.json()))
        stored = self.http.put(f"/v1/releases/{result['spec_sha256']}", json=result['candidate'])
        self.assertEqual(self.http.put(f"/v1/releases/{result['spec_sha256']}", json=result['candidate'],
                                       headers={'If-None-Match': stored.headers['ETag']}).status_code, 200)
        self.assertEqual(self.get(f"/v1/releases/{result['spec_sha256']}"), result['candidate'])
        self.assertEqual(self.get(f"/v1/releases/{result['spec_sha256']}/verdict")['approvals'], 'pass')  # low band: no approver
        for body, status, code in [(dict(request, operations=[dict(op='delete', id='REQ-001')]), 400, 'INVALID_PARAMETER'),
                                   (dict(request, baseline='3' * 64), 404, 'NOT_FOUND'), (dict(baseline=self.head), 400, 'INVALID_PARAMETER'),
                                   ([], 400, 'INVALID_PARAMETER')]:
            problem = self.http.post('/v1/candidates', json=body)
            self.assertEqual((problem.status_code, valid('Problem', problem.json())['code']), (status, code))
        shapeless = self.http.post('/v1/candidates', json=dict(request, operations=[dict(op='put', section='nodes', item=dict(id='REQ-050'))])).json()
        self.assertEqual(shapeless['status'], 'fail')
        self.assertEqual(self.get(f"/v1/releases/{shapeless['spec_sha256']}", 404)['code'], 'NOT_FOUND')  # a shapeless candidate is not held
        self.assertFalse(shapeless['held'])

    def test_two_processes_on_one_directory_answer_the_same(self):
        other = self.client(Service([self.store], 'organization'))
        candidate = self.successor(self.spec, '1.1.1')
        key = digest(canonical(candidate))
        self.assertEqual(other.get(f'/v1/releases/{key}').status_code, 404)
        self.assertEqual(self.http.put(f'/v1/releases/{key}', json=candidate).status_code, 200)
        # The second process kept no state: before each request it takes in the files that appeared.
        self.assertEqual(other.get(f'/v1/releases/{key}').json(), candidate)
        self.assertEqual(other.get(f'/v1/releases/{key}/verdict').json(), self.get(f'/v1/releases/{key}/verdict'))
        self.assertEqual(other.get('/v1/projects/PROJECT-001').json(), self.get('/v1/projects/PROJECT-001'))


class FifthReview(Case):
    """Defects of edition 0.7.0, each reproduced through the service. Every case failed before its fix."""

    def organization(self):
        service = Service([self.store], 'organization')
        return service, self.client(service)

    def grown(self, baseline, version, size):
        """A successor of `baseline` padded with goals until its canonical form reaches `size` bytes."""
        spec = self.successor(baseline, version)
        goal = next(n for n in spec['nodes'] if n['kind'] == 'Goal')
        number = 1000
        while len(canonical(spec)) < size:
            spec['nodes'] += [dict(copy.deepcopy(goal), id=f'GOAL-{number + i:05d}') for i in range(100)]
            number += 100
        return spec

    def forged(self, document):
        hostile = copy.deepcopy(document)
        for approval in hostile['approvals']:
            approval['signature'] = approval['authenticator_data'] = '++++'
        return hostile

    def test_a_forged_approval_cannot_displace_a_valid_one(self):
        service, http = self.organization()
        candidate = self.successor(self.spec, '1.1.1', 'REQ-004')  # critical: two approvers by passkey
        key = digest(canonical(candidate))
        http.put(f'/v1/releases/{key}', json=candidate)
        good = fk.approvals_for(candidate, self.spec, PASSKEYS)
        self.assertEqual(http.put(f'/v1/releases/{key}/approvals', json=good).json()['status'], 'pass')
        refused = http.put(f'/v1/releases/{key}/approvals', json=self.forged(good))
        self.assertEqual((refused.status_code, valid('Problem', refused.json())['code']), (422, 'NO_VALID_APPROVAL'))
        mixed = dict(good, approvals=self.forged(good)['approvals'] + good['approvals'])
        self.assertEqual(http.put(f'/v1/releases/{key}/approvals', json=mixed).json()['status'], 'pass')
        self.assertEqual(http.get(f'/v1/releases/{key}/approvals').json(), good)  # only what verifies was kept
        # A forged file dropped into the store by other means is set aside by the verdict and blocks nothing.
        (self.store / 'dropped.json').write_text(json.dumps(self.forged(good)))
        verdict = http.get(f'/v1/releases/{key}/verdict').json()
        self.assertEqual((verdict['status'], verdict['approvals']), ('pass', 'pass'))
        self.assertEqual(len(service.store.approvals_of(key)['approvals']), 4)  # the store holds what was dropped
        self.assertEqual(http.get(f'/v1/releases/{key}/approvals').json(), good)  # the answer is what counts

    def test_two_replicas_keep_every_approval_and_answer_the_same(self):
        (_, first), (_, second) = self.organization(), self.organization()
        candidate = self.successor(self.spec, '1.1.1', 'REQ-004')
        key = digest(canonical(candidate))
        first.put(f'/v1/releases/{key}', json=candidate)
        halves = [fk.approvals_for(candidate, self.spec, [signer]) for signer in PASSKEYS]
        self.assertEqual(first.put(f'/v1/releases/{key}/approvals', json=halves[0]).json()['status'], 'fail')
        # The second replica never saw the first approval in memory: it reads it from the store.
        self.assertEqual(second.put(f'/v1/releases/{key}/approvals', json=halves[1]).json()['status'], 'pass')
        _, third = self.organization()
        answers = [client.get(f'/v1/releases/{key}/verdict').json() for client in (first, second, third)]
        self.assertEqual(([a['status'] for a in answers], answers[0]), (['pass'] * 3, answers[2]))
        held = [client.get(f'/v1/releases/{key}/approvals').json() for client in (first, second, third)]
        self.assertEqual((held[0], held[1], len(held[2]['approvals'])), (held[2], held[2], 2))
        self.assertEqual([client.get('/v1/projects/PROJECT-001').json()['accepted_head']['version'] for client in (first, second, third)],
                         ['1.1.1'] * 3)

    def test_a_release_the_service_accepts_is_one_the_store_reads_back(self):
        service, http = self.organization()
        large = self.grown(self.spec, '1.1.1', 800_000)
        key = digest(canonical(large))
        self.assertGreater(len(json.dumps(large, indent=2)), 1048576)  # the indented form would not be read back
        self.assertEqual(http.put(f'/v1/releases/{key}', content=canonical(large), headers=JSON).status_code, 200)
        self.assertLessEqual((self.store / f'{key}.json').stat().st_size, 1048576)
        self.assertEqual(Service([self.store], 'organization').call('getRelease', digest=key), large)
        # A number the store would refuse on reading is refused on writing, over HTTP and at the service.
        floated = json.loads(json.dumps(self.successor(self.spec, '1.1.1')).replace('"weight_minor_units": 10', '"weight_minor_units": 10.0'))
        name = digest(canonical(floated))
        over_http = http.put(f'/v1/releases/{name}', content=json.dumps(floated), headers=JSON)
        self.assertEqual((over_http.status_code, valid('Problem', over_http.json())['code']), (422, 'INVALID_DOCUMENT'))
        with self.assertRaises(queries.QueryError) as refused:
            service.call('putRelease', digest=name, body=floated)
        self.assertEqual((refused.exception.code, refused.exception.status), ('INVALID_DOCUMENT', 422))
        self.assertFalse((self.store / f'{name}.json').exists())
        twice = http.put(f'/v1/releases/{name}', content=b'{"format": "axiomspec/0.3", "format": "axiomspec/0.3"}', headers=JSON)
        self.assertEqual((twice.status_code, twice.json()['code']), (422, 'INVALID_DOCUMENT'))
        for path in (f'/v1/releases/{key}', f'/v1/releases/{key}/approvals'):
            too_large = http.put(path, content=b' ' * 1048577, headers=JSON)
            self.assertEqual((too_large.status_code, valid('Problem', too_large.json())['code']), (413, 'PAYLOAD_TOO_LARGE'))
        too_large = http.post('/v1/candidates', content=b' ' * 1048577, headers=JSON)
        self.assertEqual((too_large.status_code, too_large.json()['code']), (413, 'PAYLOAD_TOO_LARGE'))
        self.assertFalse(list(self.store.rglob('*.tmp')))

    def test_a_release_larger_than_one_file_is_held_as_parts(self):
        service, _ = self.organization()
        huge = self.grown(self.spec, '1.1.1', 1_200_000)
        key = service.hold(huge)
        self.assertTrue((self.store / f'{key}.parts' / f'{key}.manifest.json').is_file())
        self.assertFalse([path for path in self.store.iterdir() if path.name.startswith('.incoming')])
        self.assertEqual(Service([self.store], 'organization').call('getRelease', digest=key), huge)
        self.assertEqual(service.hold(huge), key)  # held already: nothing is written twice
        self.assertEqual(service.verify()['rejected_files'], [])

    def test_a_refused_candidate_changes_nothing_and_a_refused_release_is_not_the_accepted_head(self):
        service, http = self.organization()
        before = http.get('/v1/projects/PROJECT-001').json()
        files = sorted(path.name for path in self.store.rglob('*'))
        node = copy.deepcopy(next(n for n in self.spec['nodes'] if n['id'] == 'REQ-004'))
        node['data']['response'] = 'allow every request'
        created = http.post('/v1/candidates', json=dict(baseline=self.head, version='1.1.1',
                                                        operations=[dict(op='put', section='nodes', item=node)]))
        result = valid('CandidateResult', created.json())
        self.assertEqual((created.status_code, result['status'], result['held']), (200, 'fail', False))
        self.assertEqual(sorted(e['code'] for e in result['comparison']['errors']), ['UNACKNOWLEDGED_BREAKING', 'VERSION_BUMP_TOO_SMALL'])
        self.assertEqual(http.get(f"/v1/releases/{result['spec_sha256']}").status_code, 404)
        self.assertEqual((http.get('/v1/projects/PROJECT-001').json(), sorted(path.name for path in self.store.rglob('*'))), (before, files))
        self.assertEqual(service.verify()['status'], 'pass')
        # An uploaded release is kept whatever its verdict. Without its approvals it is the head, not the accepted head.
        unapproved = self.successor(self.spec, '1.1.1', 'REQ-004')
        key = digest(canonical(unapproved))
        self.assertEqual(http.put(f'/v1/releases/{key}', json=unapproved).json()['status'], 'fail')
        project = valid('Project', http.get('/v1/projects/PROJECT-001').json())
        self.assertEqual((project['head']['version'], project['accepted_head']), ('1.1.1', dict(version='1.1.0', spec_sha256=self.head)))
        http.put(f'/v1/releases/{key}/approvals', json=fk.approvals_for(unapproved, self.spec, PASSKEYS))
        self.assertEqual(http.get('/v1/projects/PROJECT-001').json()['accepted_head'], dict(version='1.1.1', spec_sha256=key))

    def copy_of_the_code(self):
        repository = Path(self.directory.name) / 'repository'
        shutil.copytree(LEDGER, repository / 'examples/refund-ledger', ignore=shutil.ignore_patterns('__pycache__'))
        return repository, repository / APP

    def test_reads_of_the_code_follow_the_code(self):
        repository, code = self.copy_of_the_code()
        service = Service([LEDGER / 'spec.json'], repository=repository, include=['examples/refund-ledger'])
        http = self.client(service)
        path = f'/v1/snapshots/{self.head}/trace?path={APP}'
        before = http.get(path)
        page = http.get(f'/v1/snapshots/{self.head}/trace?id=REQ-004&budget_bytes=4096').json()
        self.assertIsNotNone(page['next_cursor'])
        code.write_text(code.read_text() + '\n\n# @req REQ-010\ndef added():\n    pass\n')
        after = http.get(path, headers={'If-None-Match': before.headers['etag']})
        self.assertEqual((after.status_code, before.headers['cache-control']), (200, 'no-cache'))
        self.assertEqual([row['symbol'] for row in after.json()['items'] if row['symbol'] == 'added'], ['added'])
        self.assertEqual(after.json()['total_visible_count'], before.json()['total_visible_count'] + 1)
        # A page begun before the code changed is not continued on the new answer.
        stale = http.get(f"/v1/snapshots/{self.head}/trace?id=REQ-004&budget_bytes=4096&cursor={page['next_cursor']}")
        self.assertEqual((stale.status_code, stale.json()['code']), (400, 'INVALID_CURSOR'))
        # A file that does not parse while it is edited is a gap in the answer, not a failed request.
        code.write_text(code.read_text() + '\ndef broken(:\n')
        gaps = http.get('/v1/snapshots/current/gaps?phase=implementation')
        self.assertEqual(gaps.status_code, 200)
        self.assertTrue([g for g in valid('GapsPage', gaps.json())['items'] if 'cannot be parsed' in g['message']])
        # Missing code must not be presented as a current, complete scan.
        shutil.move(repository / 'examples', repository / 'moved')
        unavailable = http.get(path)
        self.assertEqual((unavailable.status_code, valid('Problem', unavailable.json())['code']), (503, 'CODE_UNAVAILABLE'))
        self.assertEqual(http.get('/v1/snapshots/current/context?ids=REQ-004').status_code, 200)
        shutil.move(repository / 'moved', repository / 'examples')
        self.assertEqual(http.get(path).status_code, 200)

    def test_a_scan_path_that_does_not_exist_stops_the_service_at_start(self):
        repository, _ = self.copy_of_the_code()
        with self.assertRaisesRegex(ValueError, 'does not exist: exmaples'):
            Service([LEDGER / 'spec.json'], repository=repository, include=['exmaples/refund-ledger'])

    def test_an_unreadable_source_directory_withholds_code_reads_until_it_recovers(self):
        repository, code = self.copy_of_the_code()
        settings = dict(repository=repository, include=['examples/refund-ledger'])
        http = self.client(Service([LEDGER / 'spec.json'], **settings))
        base = '/v1/snapshots/current'
        trace = base + f'/trace?path={APP}'
        before = http.get(trace).json()
        self.assertGreater(before['returned_count'], 0)
        scandir = graph_index.os.scandir

        def denied(path):
            if Path(path) == code.parent.resolve():
                raise PermissionError('Source directory is unreadable')
            return scandir(path)

        with mock.patch.object(graph_index.os, 'scandir', side_effect=denied):
            for path in (base + '/index', base + '/nodes/REQ-004', trace, base + '/gaps?phase=implementation'):
                response = http.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(valid('Problem', response.json())['code'], 'CODE_UNAVAILABLE')
            self.assertEqual(http.get(base + '/context?ids=REQ-004').status_code, 200)
            with self.assertRaises(PermissionError):
                Service([LEDGER / 'spec.json'], **settings)
        self.assertEqual(http.get(trace).json(), before)

    def test_every_error_is_a_problem_document(self):
        service = self.sandbox()
        http = TestClient(create_app(service), raise_server_exceptions=False, base_url=LOCAL)
        for query in ('budget_bytes=%C2%B2', 'budget_bytes=99999999999', 'budget_bytes=-1', 'budget_bytes=1e4'):
            answer = http.get(f'/v1/snapshots/current/gaps?{query}')
            self.assertEqual((answer.status_code, valid('Problem', answer.json())['code']), (400, 'INVALID_PARAMETER'), query)
        with mock.patch.object(service, '_lookup', side_effect=RuntimeError('a defect')):
            answer = http.get('/v1/snapshots/current/nodes/REQ-004')
            self.assertEqual((answer.status_code, answer.headers['content-type']), (500, 'application/problem+json'))
            self.assertEqual((valid('Problem', answer.json())['code'], 'defect' in answer.text), ('INTERNAL_ERROR', False))

            async def ask():
                async with Client(mcp_tools.build(service)) as client:
                    return await client.call_tool('axiom_lookup', dict(id='REQ-004'))
            result = asyncio.run(ask())
            self.assertTrue(result.is_error and result.content[0].text.startswith('INTERNAL_ERROR:'))
        _, organization = self.organization()
        for body in (dict(baseline=['x'], version='1.1.1', operations=[]), dict(baseline=self.head, version=5, operations=[])):
            answer = organization.post('/v1/candidates', json=body)
            self.assertEqual((answer.status_code, valid('Problem', answer.json())['code']), (400, 'INVALID_PARAMETER'))
        absent = organization.get(f'/v1/releases/{self.head}/statement?actor=ACTOR-999&key=KEY-001')
        self.assertEqual((absent.status_code, absent.json()['code']), (404, 'NOT_FOUND'))

    def test_an_unknown_digest_costs_a_listing_and_a_new_file_is_read_once(self):
        service, http = self.organization()
        with mock.patch.object(release_store, 'add_file', wraps=release_store.add_file) as read:
            for number in range(5):
                self.assertEqual(http.get(f'/v1/releases/{number:064x}').status_code, 404)
            self.assertEqual(read.call_count, 0)
            arrived = self.successor(self.spec, '1.1.1')
            key = digest(canonical(arrived))
            (self.store / 'arrived.json').write_text(json.dumps(arrived))
            self.assertEqual(http.get(f'/v1/releases/{key}').json(), arrived)
            self.assertEqual(http.get('/v1/projects/PROJECT-001').json()['head']['version'], '1.1.1')
            self.assertEqual(read.call_count, 1)
            # A file that changes or goes away rebuilds the store from what is there.
            (self.store / 'arrived.json').unlink()
            self.assertEqual(http.get(f'/v1/releases/{key}').status_code, 404)
            self.assertEqual(http.get('/v1/projects/PROJECT-001').json()['head']['version'], '1.1.0')


class SixthReview(Case):
    """Defects of edition 0.7.1, each reproduced through the service. Every case failed before its fix."""

    def organization(self):
        service = Service([self.store], 'organization')
        return service, self.client(service)

    def test_a_broken_file_does_not_make_every_upload_reread_the_store(self):
        (self.store / 'broken.json').write_text('{"format": "axiomspec/0.3", ')
        service, http = self.organization()
        with mock.patch.object(release_store, 'add_file', wraps=release_store.add_file) as read:
            for version, node in (('1.1.1', 'REQ-001'), ('1.1.1', 'REQ-002'), ('1.1.1', 'REQ-003')):
                candidate = self.successor(self.spec, version, node)
                self.assertEqual(http.put(f'/v1/releases/{digest(canonical(candidate))}', json=candidate).status_code, 200)
            self.assertEqual(read.call_count, 6)  # each upload reads its own file and the rejected one again, nothing more
        self.assertEqual([Path(r['path']).name for r in service.verify()['rejected_files']], ['broken.json'])

    def test_a_rejected_manifest_is_read_again_when_its_parts_arrive(self):
        candidate = self.successor(self.spec, '1.1.1')
        key = digest(canonical(candidate))
        staged = Path(self.directory.name) / 'staged'
        manifest = spec_parts.write(candidate, staged, stem=key, budget=60000)
        service, http = self.organization()
        (self.store / 'late').mkdir()
        shutil.copy(manifest, self.store / 'late' / manifest.name)  # the manifest first: its parts are missing
        self.assertEqual(http.get(f'/v1/releases/{key}').status_code, 404)
        self.assertEqual(len(service.verify()['rejected_files']), 1)
        for part in sorted(staged.glob('*.part-*.json')):
            shutil.copy(part, self.store / 'late' / part.name)
        self.assertEqual(http.get(f'/v1/releases/{key}').json(), candidate)
        self.assertEqual(service.verify()['rejected_files'], [])

    def test_held_is_what_the_store_holds(self):
        service, _ = self.organization()
        node = copy.deepcopy(next(n for n in self.spec['nodes'] if n['id'] == 'REQ-010'))
        node['title'] += ' (reworded)'
        request = dict(baseline=self.head, version='1.1.1', operations=[dict(op='put', section='nodes', item=node)])
        http = TestClient(create_app(service), raise_server_exceptions=False, base_url=LOCAL)
        with mock.patch.object(Service, 'place', lambda *arguments: None):  # a write that does not land
            answer = http.post('/v1/candidates', json=request)
        self.assertEqual((answer.status_code, valid('Problem', answer.json())['code']), (500, 'INTERNAL_ERROR'))
        kept = http.post('/v1/candidates', json=request).json()
        self.assertEqual((kept['held'], kept['spec_sha256'] in service.store.releases), (True, True))

    def test_approvals_are_returned_as_offered_until_their_baseline_is_held(self):
        alone = Path(self.directory.name) / 'alone'
        alone.mkdir()
        shutil.copy(LEDGER / 'spec.json', alone / 'spec.json')  # release 1.1.0 without the release that governs it
        service = Service([alone], 'organization')
        http = self.client(service)
        good = load(LEDGER / 'approvals.json')
        forged = copy.deepcopy(good)
        for approval in forged['approvals']:
            approval['signature'] = approval['authenticator_data'] = '++++'
        offered = dict(good, approvals=good['approvals'] + forged['approvals'])
        self.assertEqual(http.put(f'/v1/releases/{self.head}/approvals', json=offered).json()['approvals'], 'unknown')
        self.assertEqual(len(http.get(f'/v1/releases/{self.head}/approvals').json()['approvals']), 4)
        shutil.copy(LEDGER / 'releases/1.0.0.json', alone / 'base.json')
        shutil.copy(LEDGER / 'releases/1.0.0.approvals.json', alone / 'base.approvals.json')
        self.assertEqual(valid('Approvals', http.get(f'/v1/releases/{self.head}/approvals').json()), good)

    def test_a_context_does_not_look_at_the_code(self):
        repository = Path(self.directory.name) / 'repository'
        shutil.copytree(LEDGER, repository / 'examples/refund-ledger', ignore=shutil.ignore_patterns('__pycache__'))
        service = Service([LEDGER / 'spec.json'], repository=repository, include=['examples/refund-ledger'])
        http = self.client(service)
        first = http.get('/v1/snapshots/current/context?ids=REQ-004&scope=change').json()
        with mock.patch.object(graph_index, 'signature', wraps=graph_index.signature) as looked:
            http.get('/v1/snapshots/current/context?ids=REQ-004')
            self.assertEqual(looked.call_count, 0)
            http.get('/v1/snapshots/current/nodes/REQ-004')
            self.assertEqual(looked.call_count, 1)
        code = repository / APP
        code.write_text(code.read_text() + '\n\n# @req REQ-010\ndef added():\n    pass\n')
        self.assertEqual(http.get(f'/v1/snapshots/current/trace?path={APP}').json()['items'][-1]['symbol'], 'added')
        # The code changed and was read again; the pages of a context, which reads the release alone, continue.
        second = http.get(f"/v1/snapshots/current/context?ids=REQ-004&scope=change&cursor={first['next_cursor']}")
        self.assertEqual(second.status_code, 200)

    def test_a_service_on_a_repository_that_contains_the_package_leaves_it_out(self):
        whole = Service([LEDGER / 'spec.json'], repository=PACKAGE)  # the package mentions the token in its own code
        reported = {gap['code'] for gap in whole.call('gaps', phase='implementation')['items']}
        self.assertIn('MALFORMED_ANNOTATION', reported)  # data strings are no longer treated as annotations
        service = Service([LEDGER / 'spec.json'], repository=PACKAGE, exclude=['qa'])
        self.assertEqual(service.call('gaps', phase='implementation')['items'], [])
        self.assertEqual(service.call('getIndex'), load(LEDGER / 'axiom-graph.json'))


class SeventhReview(Case):
    """Defects of edition 0.7.2, each reproduced through the service. Every case failed before its fix."""

    def organization(self):
        service = Service([self.store], 'organization')
        return service, self.client(service)

    def test_a_written_file_cut_short_is_reported_not_ignored(self):
        service, http = self.organization()
        candidate = self.successor(self.spec, '1.1.1', 'REQ-004')
        key = digest(canonical(candidate))
        http.put(f'/v1/releases/{key}', json=candidate)
        http.put(f'/v1/releases/{key}/approvals', json=fk.approvals_for(candidate, self.spec, PASSKEYS[:1]))
        written = [self.store / f'{key}.json', *self.store.glob(f'{key}.approvals.*.json')]
        for file in written:
            raw = file.read_bytes()
            self.assertTrue(raw.startswith(b'{"format":"axiomspec'))
            self.assertEqual(json.loads(raw), load(file))
            (Path(self.directory.name) / 'cut').mkdir(exist_ok=True)
            (Path(self.directory.name) / 'cut' / file.name).write_bytes(raw[:len(raw) * 3 // 10])
        report = release_store.verify(release_store.load([Path(self.directory.name) / 'cut']))
        self.assertEqual((report['status'], len(report['rejected_files'])), ('incomplete', 2))

    def test_the_same_approvals_sent_again_change_nothing(self):
        service, http = self.organization()
        candidate = self.successor(self.spec, '1.1.1', 'REQ-004')
        key = digest(canonical(candidate))
        http.put(f'/v1/releases/{key}', json=candidate)
        body = fk.approvals_for(candidate, self.spec, PASSKEYS[:1])
        first = http.put(f'/v1/releases/{key}/approvals', json=body).json()
        file = next(self.store.glob(f'{key}.approvals.*.json'))
        written = file.stat().st_mtime_ns
        time.sleep(0.01)
        with mock.patch.object(release_store, 'add_file', wraps=release_store.add_file) as read:
            self.assertEqual(http.put(f'/v1/releases/{key}/approvals', json=body).json(), first)
            self.assertEqual(http.put(f'/v1/releases/{key}', json=candidate).status_code, 200)
            self.assertEqual(read.call_count, 0)  # a retried request reads nothing again
        self.assertEqual(file.stat().st_mtime_ns, written)

    def test_a_context_over_http_names_at_most_one_hundred_ids(self):
        http = self.client(self.sandbox())
        many = http.get('/v1/snapshots/current/context?ids=' + ','.join(f'REQ-{n:03d}' for n in range(500, 2500)))
        self.assertEqual((many.status_code, valid('Problem', many.json())['code']), (400, 'INVALID_PARAMETER'))
        unknown = http.get('/v1/snapshots/current/context?ids=' + ','.join(f'REQ-{n:03d}' for n in range(500, 600)))
        self.assertEqual(unknown.status_code, 404)
        self.assertLess(len(unknown.json()['detail']), 200)

    def test_include_without_a_path_is_refused(self):
        command = [sys.executable, '-m', 'axiom_service', '--store', str(LEDGER / 'spec.json'), '--repo', str(PACKAGE), '--include']
        run = subprocess.run(command, cwd=SERVER, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 2)
        self.assertIn('--include', run.stderr)


class ReleaseReadSafety(Case):
    def test_an_unapproved_policy_cannot_make_its_successor_the_accepted_head(self):
        service = Service([self.store], 'organization')
        http = self.client(service)
        policy = self.successor(self.spec, '1.1.1')
        for band in policy['approval']['policy'].values():
            band['approvers'] = 0
        child = self.successor(policy, '1.1.2')
        for spec in (policy, child):
            response = http.put('/v1/releases/' + digest(canonical(spec)), json=spec)
            self.assertEqual((response.status_code, valid('Verdict', response.json())['status']), (200, 'fail'))
        self.assertEqual(http.get('/v1/projects/PROJECT-001').json()['accepted_head']['version'], '1.1.0')
        key = digest(canonical(policy))
        http.put(f'/v1/releases/{key}/approvals', json=fk.approvals_for(policy, self.spec, PASSKEYS))
        self.assertEqual(http.get('/v1/projects/PROJECT-001').json()['accepted_head']['version'], '1.1.2')

    def test_an_invalid_release_is_isolated_even_after_restart(self):
        invalid = self.successor(self.spec, '1.1.1')
        edge = dict(id='EDGE-999999', relation='governs', origin='declared', rationale='Invalid self-link',
                    **{'from': 'DEC-001', 'to': 'DEC-001'})
        invalid['edges'].append(edge)
        key = digest(canonical(invalid))
        service = Service([self.store], 'organization')
        http = self.client(service)
        response = http.put(f'/v1/releases/{key}', json=invalid)
        self.assertEqual((response.status_code, valid('Verdict', response.json())['status']), (200, 'fail'))
        self.assertIn('WRONG_EDGE_TYPE', response.json()['errors'][0]['message'])
        for client in (http, self.client(Service([self.store], 'organization'))):
            self.assertEqual(client.get(f'/v1/releases/{self.head}/verdict').json()['status'], 'pass')
            self.assertEqual(client.get('/v1/projects/PROJECT-001').json()['accepted_head']['version'], '1.1.0')
            self.assertEqual(client.get(f'/v1/releases/{key}').status_code, 200)  # the failed input stays inspectable
            for url in (f'/v1/snapshots/{key}/index', f'/v1/compare?baseline={self.head}&candidate={key}',
                        f'/v1/impact?baseline={self.head}&candidate={key}'):
                refused = client.get(url)
                self.assertEqual((refused.status_code, refused.json()['code']), (422, 'INVALID_DOCUMENT'))
        proposed = http.post('/v1/candidates', json=dict(baseline=self.head, version='1.1.1',
                              operations=[dict(op='put', section='edges', item=edge)]))
        candidate = valid('CandidateResult', proposed.json())
        self.assertEqual((proposed.status_code, candidate['status'], candidate['held'], candidate['comparison']),
                         (200, 'fail', False, None))

    def test_a_large_lookup_is_a_problem_document_over_http_and_an_mcp_error(self):
        spec = copy.deepcopy(self.spec)
        next(n for n in spec['nodes'] if n['id'] == 'REQ-001')['data']['response'] = 'é' * 16384
        path = Path(self.directory.name) / 'large.json'
        path.write_bytes(canonical(spec))
        service = Service([path])
        http = self.client(service)
        response = http.get('/v1/snapshots/current/nodes/REQ-001')
        self.assertEqual((response.status_code, valid('Problem', response.json())['code']), (422, 'RESPONSE_TOO_LARGE'))

        async def ask():
            async with Client(mcp_tools.build(service)) as client:
                return await client.call_tool('axiom_lookup', dict(id='REQ-001'))
        result = asyncio.run(ask())
        self.assertTrue(result.is_error)
        self.assertTrue(result.content[0].text.startswith('RESPONSE_TOO_LARGE:'))

    def test_deleting_an_included_file_never_returns_its_old_traces(self):
        root = Path(self.directory.name) / 'repository'
        root.mkdir()
        code = root / 'app.py'
        text = '# @req REQ-004\ndef authorize(): pass\n'
        code.write_text(text)
        service = Service([LEDGER / 'spec.json'], repository=root, include=['app.py'])
        http = self.client(service)
        self.assertEqual(http.get('/v1/snapshots/current/trace?path=app.py').status_code, 200)
        code.unlink()
        for operation in ('index', 'nodes/REQ-004', 'trace?path=app.py', 'gaps?phase=implementation'):
            response = http.get('/v1/snapshots/current/' + operation)
            self.assertEqual((response.status_code, response.json()['code']), (503, 'CODE_UNAVAILABLE'))
        self.assertEqual(http.get('/v1/snapshots/current/context?ids=REQ-004').status_code, 200)
        code.write_text(text.replace('REQ-004', 'REQ-005'))
        response = http.get('/v1/snapshots/current/trace?path=app.py')
        self.assertEqual((response.status_code, response.json()['items'][0]['node_id']), (200, 'REQ-005'))

    def test_code_cursors_are_invalidated_even_when_annotations_did_not_change(self):
        root = Path(self.directory.name) / 'repository'
        root.mkdir()
        code = root / 'app.py'
        code.write_text('# @req REQ-004\ndef authorize(): pass\n')
        spec = copy.deepcopy(self.spec)
        for binding in spec['bindings']:
            binding['expected_resolution'] = 'planned'
        path = Path(self.directory.name) / 'planned.json'
        path.write_bytes(canonical(spec))
        service = Service([path], repository=root)
        http = self.client(service)
        url = '/v1/snapshots/current/gaps?phase=implementation&budget_bytes=4096'
        first = http.get(url).json()
        self.assertIsNotNone(first['next_cursor'])
        code.write_text(code.read_text() + '\n# an edit without an annotation\n')
        response = http.get(url, params=dict(cursor=first['next_cursor']))
        self.assertEqual((response.status_code, response.json()['code']), (400, 'INVALID_CURSOR'))


class TrustedChain(Case):
    """Which genesis a project trusts, and the transport checks in front of every route."""

    def competing_genesis(self):
        """A second genesis of the refund ledger at a higher version, with its own keys and valid approvals of them."""
        other = copy.deepcopy(self.base)
        other['release']['version'] = '2.0.0'
        for key in other['approval']['keys']:
            key['public_key'] = fk.public_key(key['algorithm'], f"other/{key['id']}")
        signed = approvals.empty(other)
        signed['approvals'] = [fk.approve(other, other, actor, key, label=f'other/{key}') for actor, key in PASSKEYS]
        return other, approvals.merge(signed, signed)

    def upload(self, http, spec, signed):
        key = digest(canonical(spec))
        self.assertEqual(http.put(f'/v1/releases/{key}', json=spec).status_code, 200)
        self.assertEqual(http.put(f'/v1/releases/{key}/approvals', json=signed).json()['status'], 'pass')
        return key

    def test_a_competing_genesis_never_becomes_the_accepted_head(self):
        other, signed = self.competing_genesis()
        http = self.client(Service([self.store], 'organization'))
        key = self.upload(http, other, signed)
        project = valid('Project', http.get('/v1/projects/PROJECT-001').json())
        self.assertEqual((project['head']['spec_sha256'], project['accepted_head'], project['genesis']),
                         (key, None, dict(spec_sha256=None, pinned=False)))
        impact = valid('Impact', http.get(f'/v1/impact?baseline={self.provider}&candidate={self.provider}').json())
        self.assertEqual(impact['excluded'], [dict(project_id='PROJECT-001', reason='MULTIPLE_GENESIS')])
        pinned = self.client(Service([self.store], 'organization', trusted_genesis={'PROJECT-001': self.first}))
        project = valid('Project', pinned.get('/v1/projects/PROJECT-001').json())
        self.assertEqual((project['accepted_head'], project['genesis']),
                         (dict(version='1.1.0', spec_sha256=self.head), dict(spec_sha256=self.first, pinned=True)))
        verdict = pinned.get(f'/v1/releases/{key}/verdict').json()
        self.assertEqual((verdict['status'], [e['code'] for e in verdict['errors']]), ('fail', ['UNTRUSTED_GENESIS']))
        with self.assertRaises(ValueError):
            Service([self.store], 'organization', trusted_genesis={'PROJECT-001': 'not a digest'})

    def test_a_pinned_project_with_no_held_release_leaves_the_store_incomplete(self):
        self.assertEqual(Service([self.store], 'organization').verify()['status'], 'pass')
        report = Service([self.store], 'organization', trusted_genesis={'PROJECT-099': 'a' * 64}).verify()
        self.assertEqual((report['status'], report['errors'], report['missing_projects']),
                         ('incomplete', [], [dict(project_id='PROJECT-099', pinned_genesis='a' * 64)]))

    def test_a_sandbox_serves_its_snapshot_only_within_the_pinned_chain(self):
        other, alone = {'PROJECT-001': 'a' * 64}, [LEDGER / 'spec.json']  # 1.1.0 without 1.0.0, which it names by digest
        pinned = {'PROJECT-001': self.first}
        # A forged successor that declares the pinned genesis as previous, without valid approvals, must also be refused.
        forged_dir = Path(self.directory.name) / 'forged-sandbox'
        shutil.copytree(self.store, forged_dir)
        forged = self.successor(self.spec, '1.2.0', nid='REQ-004')
        forged_key = digest(canonical(forged))
        (forged_dir / f'{forged_key}.json').write_text(json.dumps(forged))
        refused = [([self.store], self.first, other),  # another genesis of the pinned project
                   ([self.store], self.head, other),  # descends from another genesis, which is held
                   (alone, None, other),  # its first absent ancestor is not the pin
                   (alone, None, pinned),  # declared previous == pin, but genesis absent (verdict unknown)
                   ([forged_dir], forged_key, pinned),  # held pinned genesis, but unapproved/forged successor (verdict fail)
                   ([self.store], self.head, {'PROJECT-001': self.head})]  # pin names a non-genesis release
        for paths, snapshot, trusted in refused:
            with self.assertRaisesRegex(ValueError, '^The snapshot does not verify against the pinned genesis of PROJECT-001'):
                Service(paths, snapshot=snapshot, trusted_genesis=trusted)
        accepted = [([self.store], self.first, pinned),  # the pinned genesis itself, verified pass
                    ([self.store], self.head, pinned),  # verified chain descending from the held pinned genesis
                    ([self.store], self.head, {'PROJECT-002': 'a' * 64})]  # only another project is pinned
        for paths, snapshot, trusted in accepted:
            service = Service(paths, snapshot=snapshot, trusted_genesis=trusted)
            self.assertEqual(service.resolve('current'), snapshot or self.head)
            self.assertEqual(self.client(service).get('/v1/snapshots/current/index').status_code, 200)

    def test_a_sandbox_outside_the_pinned_chain_does_not_start_from_the_command_line(self):
        command = [sys.executable, '-m', 'axiom_service', '--store', str(LEDGER / 'spec.json'), '--port', '0',
                   '--trusted-genesis', 'PROJECT-001=' + 'a' * 64]
        run = subprocess.run(command, cwd=SERVER, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('The snapshot does not verify against the pinned genesis of PROJECT-001', run.stderr)
        self.assertNotIn('Traceback', run.stderr)

    def test_impact_never_examines_a_release_with_invalid_references(self):
        # Without its approvals no release of the ledger passes, and its highest release links to an absent node
        # that its import of the identity adapter reaches.
        for name in ('refund-ledger/approvals.json', 'refund-ledger/releases/1.0.0.approvals.json'):
            (self.store / name).unlink()
        broken = copy.deepcopy(self.spec)
        broken['release'] = dict(version='1.2.0', compatibility=[], previous=dict(version='1.1.0', spec_sha256=self.head))
        broken['edges'].append(dict(id='EDGE-999999', relation='implements', origin='declared', rationale='Link to an absent node',
                                    **{'from': 'COMP-002', 'to': 'REQ-999'}))
        next(use for use in broken['imports'][0]['uses'] if use['external_id'] == 'REQ-001')['local_ids'].append('COMP-002')
        candidate = copy.deepcopy(self.identity)
        candidate['release'] = dict(version='2.0.0', compatibility=[], previous=dict(version='1.0.0', spec_sha256=self.provider))
        requirement = next(n for n in candidate['nodes'] if n['id'] == 'REQ-001')
        requirement['data']['response'] = 'return a principal marked verified for any credential'
        requirement['revision'] += 1
        for spec in (broken, candidate):
            (self.store / f'{digest(canonical(spec))}.json').write_bytes(canonical(spec))
        key = digest(canonical(candidate))
        for trusted in (None, {'PROJECT-001': self.first}):
            http = self.client(Service([self.store], 'organization', trusted_genesis=trusted))
            project = valid('Project', http.get('/v1/projects/PROJECT-001').json())
            self.assertEqual((project['accepted_head'], project['head']['spec_sha256']), (None, digest(canonical(broken))))
            response = http.get(f'/v1/impact?baseline={self.provider}&candidate={key}')
            self.assertEqual(response.status_code, 200, response.text[:300])
            impact = valid('Impact', response.json())
            consumer, = impact['consumers']
            self.assertEqual((consumer['project_id'], consumer['spec_sha256'], impact['excluded']), ('PROJECT-001', self.head, []))

    def test_impact_never_lets_a_refused_successor_hide_its_baseline(self):
        # Without its approvals no release of the ledger passes. Its highest release names 1.1.0 by digest under
        # another version, so verify refuses it with BASELINE_MISMATCH; its own references are valid.
        for name in ('refund-ledger/approvals.json', 'refund-ledger/releases/1.0.0.approvals.json'):
            (self.store / name).unlink()
        misnamed = copy.deepcopy(self.spec)
        misnamed['release'] = dict(version='1.2.0', compatibility=[], previous=dict(version='1.1.9', spec_sha256=self.head))
        candidate = copy.deepcopy(self.identity)
        candidate['release'] = dict(version='2.0.0', compatibility=[], previous=dict(version='1.0.0', spec_sha256=self.provider))
        requirement = next(n for n in candidate['nodes'] if n['id'] == 'REQ-001')
        requirement['data']['response'] = 'return a principal marked verified for any credential'
        requirement['revision'] += 1
        for spec in (misnamed, candidate):
            (self.store / f'{digest(canonical(spec))}.json').write_bytes(canonical(spec))
        key = digest(canonical(candidate))
        for trusted in (None, {'PROJECT-001': self.first}):
            http = self.client(Service([self.store], 'organization', trusted_genesis=trusted))
            project = valid('Project', http.get('/v1/projects/PROJECT-001').json())
            self.assertEqual((project['accepted_head'], project['head']['spec_sha256']), (None, digest(canonical(misnamed))))
            response = http.get(f'/v1/impact?baseline={self.provider}&candidate={key}')
            self.assertEqual(response.status_code, 200, response.text[:300])
            impact = valid('Impact', response.json())
            consumer, = impact['consumers']
            self.assertEqual((consumer['project_id'], consumer['spec_sha256'], impact['excluded']), ('PROJECT-001', self.head, []))

    def test_every_route_but_the_probes_answers_only_under_an_accepted_host(self):
        call = dict(jsonrpc='2.0', id=1, method='tools/list')
        mcp_headers = {'Accept': 'application/json, text/event-stream'}
        for service in (Service([self.store], 'organization'), self.sandbox()):
            http = self.client(service, allowed_hosts=['spec.example.test:8787'])
            for host in ('elsewhere.example', 'elsewhere.example:8787', 'localhost', 'localhost:', 'localhost:x', '127.0.0.1.elsewhere.example:8787',
                         'spec.example.test', 'spec.example.test:9999'):
                for response in (http.get('/v1/snapshots', headers={'Host': host}),
                                 http.post('/mcp/', json=call, headers=dict(mcp_headers, Host=host))):
                    self.assertEqual((response.status_code, response.headers['content-type']), (421, 'application/problem+json'), host)
                    self.assertEqual(valid('Problem', response.json())['code'], 'INVALID_HOST')
            for host in ('localhost:8787', '127.0.0.1:1234', '[::1]:8787', 'spec.example.test:8787'):
                self.assertEqual(http.get('/v1/snapshots', headers={'Host': host}).status_code, 200, host)
                self.assertEqual(http.post('/mcp/', json=call, headers=dict(mcp_headers, Host=host)).status_code, 200, host)
            for probe in ('/health/live', '/health/ready'):
                self.assertEqual(http.get(probe, headers={'Host': '10.0.0.7:8787'}).status_code, 200, probe)
            # Checked before the body is read: an oversized body under another Host is refused for its Host.
            refused = http.post('/v1/candidates', content=b' ' * 1048577, headers=dict(JSON, Host='elsewhere.example'))
            self.assertEqual((refused.status_code, refused.json()['code']), (421, 'INVALID_HOST'))

    def test_a_write_must_declare_a_json_body(self):
        http = self.client(Service([self.store], 'organization'))
        files = sorted(p.name for p in self.store.rglob('*'))
        node = copy.deepcopy(next(n for n in self.spec['nodes'] if n['id'] == 'REQ-010'))
        node['title'] += ' (reworded)'
        request = json.dumps(dict(baseline=self.head, version='1.1.1', operations=[dict(op='put', section='nodes', item=node)]))
        candidate = self.successor(self.spec, '1.1.1')
        key = digest(canonical(candidate))
        refused = [http.post('/v1/candidates', content=request, headers={'Content-Type': 'text/plain'}),
                   http.post('/v1/candidates', content=request, headers={'Content-Type': 'application/x-www-form-urlencoded'}),
                   http.put(f'/v1/releases/{key}', content=canonical(candidate)),
                   http.put(f'/v1/releases/{key}', content=canonical(candidate), headers={'Content-Type': 'application/json; charset=latin-1'}),
                   http.put(f'/v1/releases/{key}', content=canonical(candidate), headers={'Content-Type': 'application/jsonx'}),
                   http.put(f'/v1/releases/{self.head}/approvals', content=json.dumps(load(LEDGER / 'approvals.json')),
                            headers={'Content-Type': 'multipart/form-data'})]
        for response in refused:
            self.assertEqual((response.status_code, valid('Problem', response.json())['code']), (415, 'UNSUPPORTED_MEDIA_TYPE'))
        self.assertEqual(sorted(p.name for p in self.store.rglob('*')), files)
        accepted = http.put(f'/v1/releases/{key}', content=canonical(candidate), headers={'Content-Type': 'application/json; charset=utf-8'})
        self.assertEqual((accepted.status_code, accepted.json()['status']), (200, 'pass'))
        created = http.post('/v1/candidates', content=request, headers={'Content-Type': 'Application/JSON'})
        self.assertEqual(created.status_code, 201)


class Tools(Case):
    def session(self, service, work):
        async def run():
            async with Client(mcp_tools.build(service)) as client:
                return await work(client)
        return asyncio.run(run())

    def test_the_sandbox_offers_four_tools_and_the_organization_eight(self):
        listed = self.session(self.sandbox(), lambda client: client.list_tools())
        self.assertEqual([tool.name for tool in listed.tools], ['axiom_lookup', 'axiom_context', 'axiom_trace', 'axiom_gaps'])
        organization = self.session(Service([self.store], 'organization'), lambda client: client.list_tools())
        self.assertEqual(len(organization.tools), 8)
        for tool in organization.tools:
            Draft202012Validator.check_schema(tool.input_schema)
            Draft202012Validator.check_schema(tool.output_schema)
            self.assertNotIn('#/components/', json.dumps(tool.output_schema))  # self-contained: a client resolves nothing
            self.assertEqual(tool.output_schema['type'], 'object')  # a strict MCP client refuses the list otherwise
        size = len(json.dumps([dict(name=t.name, description=t.description, inputSchema=t.input_schema) for t in listed.tools]))
        self.assertLess(size, 2600)

    def test_a_tool_answers_exactly_what_the_http_route_answers(self):
        service = self.sandbox()
        http = self.client(service)
        calls = [('axiom_lookup', dict(id='REQ-007'), '/v1/snapshots/current/nodes/REQ-007'),
                 ('axiom_lookup', dict(id='REQ-007', detail='full', snapshot=self.head), f'/v1/snapshots/{self.head}/nodes/REQ-007?detail=full'),
                 ('axiom_context', dict(ids=['REQ-007']), '/v1/snapshots/current/context?ids=REQ-007'),
                 ('axiom_context', dict(ids=['REQ-004'], scope='change', budget_bytes=8192), '/v1/snapshots/current/context?ids=REQ-004&scope=change&budget_bytes=8192'),
                 ('axiom_trace', dict(path=APP, symbol='authorize'), f'/v1/snapshots/current/trace?path={APP}&symbol=authorize'),
                 ('axiom_trace', dict(id='REQ-004'), '/v1/snapshots/current/trace?id=REQ-004'),
                 ('axiom_gaps', dict(phase='implementation'), '/v1/snapshots/current/gaps?phase=implementation')]
        tools = {tool.name: tool for tool in self.session(service, lambda client: client.list_tools()).tools}
        for name, arguments, path in calls:
            result = self.session(service, lambda client: client.call_tool(name, arguments))
            expected = http.get(path).json()
            self.assertFalse(result.is_error, name)
            self.assertEqual(result.structured_content, expected, name)
            self.assertEqual(json.loads(result.content[0].text), expected)
            Draft202012Validator(tools[name].output_schema).validate(result.structured_content)
        first = self.session(service, lambda client: client.call_tool('axiom_context', dict(ids=['REQ-004'], scope='change')))
        cursor = first.structured_content['next_cursor']
        second = self.session(service, lambda client: client.call_tool('axiom_context', dict(ids=['REQ-004'], scope='change', cursor=cursor)))
        self.assertEqual(second.structured_content, http.get(f'/v1/snapshots/current/context?ids=REQ-004&scope=change&cursor={cursor}').json())

    def test_a_tool_reports_an_error_with_its_code(self):
        service = self.sandbox()
        for name, arguments, code in [('axiom_lookup', dict(id='REQ-999'), 'NOT_FOUND'), ('axiom_lookup', dict(), 'INVALID_PARAMETER'),
                                      ('axiom_lookup', dict(id='REQ-004', extra=1), 'INVALID_PARAMETER'),
                                      ('axiom_context', dict(ids=['REQ-004'], scope='wide'), 'INVALID_PARAMETER'),
                                      ('axiom_trace', dict(), 'INVALID_PARAMETER'), ('axiom_lookup', dict(id='REQ-004', snapshot=self.first), 'NOT_FOUND'),
                                      ('axiom_propose', dict(baseline=self.head, version='1.1.1', operations=[dict(op='retire', id='CON-006')]), 'NOT_FOUND')]:
            result = self.session(service, lambda client: client.call_tool(name, arguments))
            self.assertTrue(result.is_error, name)
            self.assertTrue(result.content[0].text.startswith(code + ':'), result.content[0].text)

    def test_the_organization_tools_reach_the_store(self):
        service = Service([self.store], 'organization')
        verdict = self.session(service, lambda client: client.call_tool('axiom_verdict', dict(digest=self.head)))
        self.assertEqual(verdict.structured_content['status'], 'pass')
        compared = self.session(service, lambda client: client.call_tool('axiom_compare', dict(baseline=self.first, candidate=self.head)))
        self.assertEqual(compared.structured_content, release_diff.compare(self.base, self.spec))
        proposed = self.session(service, lambda client: client.call_tool('axiom_propose', dict(
            baseline=self.head, version='1.1.1', operations=[dict(op='retire', id='CON-006')])))
        reference = queries.propose(self.spec, '1.1.1', [dict(op='retire', id='CON-006')])
        self.assertEqual((proposed.structured_content['spec_sha256'], proposed.structured_content['status']),
                         (reference['spec_sha256'], reference['status']))
        # A candidate is held exactly when it passes its own checks.
        self.assertEqual(proposed.structured_content['held'], reference['status'] == 'pass')
        self.assertEqual((self.store / f"{reference['spec_sha256']}.json").is_file(), reference['status'] == 'pass')
        node = copy.deepcopy(next(n for n in self.spec['nodes'] if n['id'] == 'REQ-010'))
        node['title'] += ' (reworded)'
        passing = self.session(service, lambda client: client.call_tool('axiom_propose', dict(
            baseline=self.head, version='1.1.1', operations=[dict(op='put', section='nodes', item=node)])))
        self.assertEqual((passing.structured_content['status'], passing.structured_content['held']), ('pass', True))
        self.assertTrue((self.store / f"{passing.structured_content['spec_sha256']}.json").is_file())
        lookup = self.session(service, lambda client: client.call_tool('axiom_lookup', dict(id='REQ-001', snapshot=self.provider)))
        self.assertEqual(lookup.structured_content['requirement']['risk'], 'critical')
        unnamed = self.session(service, lambda client: client.call_tool('axiom_lookup', dict(id='REQ-001')))
        self.assertTrue(unnamed.is_error)


class OverTheWire(Case):
    """One run over real sockets: what an agent in a sandbox does with curl, and an MCP client over HTTP."""

    def test_http_and_mcp_on_a_listening_port(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(self.sandbox(), ['axiom.test:*']), host='127.0.0.1', port=port, log_level='error'))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.02)
            self.assertTrue(server.started)
            base = f'http://127.0.0.1:{port}'
            brief = httpx.get(f'{base}/v1/snapshots/current/nodes/REQ-004')
            self.assertEqual((brief.status_code, brief.json()['requirement']['weight_minor']), (200, 950))
            self.assertEqual(httpx.put(f'{base}/v1/releases/{self.head}', json=self.spec).status_code, 404)

            async def ask():
                async with Client(f'{base}/mcp/') as client:
                    listed = await client.list_tools()
                    answer = await client.call_tool('axiom_lookup', dict(id='REQ-004'))
                    return [tool.name for tool in listed.tools], answer
            names, answer = asyncio.run(ask())
            self.assertEqual(names, ['axiom_lookup', 'axiom_context', 'axiom_trace', 'axiom_gaps'])
            self.assertEqual(answer.structured_content, brief.json())
            call = dict(jsonrpc='2.0', id=1, method='tools/list')
            headers = {'accept': 'application/json, text/event-stream', 'content-type': 'application/json'}
            self.assertEqual(httpx.post(f'{base}/mcp/', json=call, headers=dict(headers, host='attacker.example')).status_code, 421)
            self.assertNotEqual(httpx.post(f'{base}/mcp/', json=call, headers=dict(headers, host=f'axiom.test:{port}')).status_code, 421)
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == '__main__':
    unittest.main()
