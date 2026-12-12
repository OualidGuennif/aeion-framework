"""Release authority, invalid-input isolation and bounded reads."""
import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'qa'))
import approvals  # noqa: E402
import check_package as qa  # noqa: E402
import fictional_keys as fk  # noqa: E402
import graph_index  # noqa: E402
import queries  # noqa: E402
import release_store  # noqa: E402


def successor(baseline, version):
    spec = copy.deepcopy(baseline)
    spec['release'] = dict(version=version, compatibility=[], previous=dict(
        version=baseline['release']['version'], spec_sha256=qa.digest(qa.canonical(baseline))))
    return spec


class ReleaseAuthority(unittest.TestCase):
    def setUp(self):
        self.spec = qa.read('examples/refund-ledger/spec.json')
        self.store = release_store.load([ROOT / 'examples'])

    def entry(self, report, spec):
        return next(r for r in report['releases'] if r['spec_sha256'] == qa.digest(qa.canonical(spec)))

    def test_an_unapproved_policy_cannot_authorize_its_descendants(self):
        policy = successor(self.spec, '1.1.1')
        for band in policy['approval']['policy'].values():
            band['approvers'] = 0
        child = successor(policy, '1.1.2')
        for spec in (policy, child):
            self.assertEqual(qa.reference_errors(spec), [])
            self.store.add_release(spec, spec['release']['version'])
        report = release_store.verify(self.store)
        self.assertEqual(self.entry(report, child)['status'], 'fail')
        self.assertIn('BASELINE_NOT_ACCEPTED', [e['code'] for e in report['errors']])
        project = next(p for p in report['projects'] if p['project_id'] == self.spec['project']['id'])
        self.assertEqual(project['accepted_head']['version'], '1.1.0')
        # Once the policy change is authorized under the old policy, its successor can pass.
        self.store.add_approvals(fk.approvals_for(policy, self.spec, [('ACTOR-001', 'KEY-001'), ('ACTOR-003', 'KEY-002')]))
        self.assertEqual(self.entry(release_store.verify(self.store), child)['status'], 'pass')

    def test_rotated_keys_need_an_approved_rotation_in_the_chain(self):
        rotation = successor(self.spec, '1.1.1')
        key = rotation['approval']['keys'][0]
        key['public_key'] = fk.public_key(key['algorithm'], 'unapproved rotation')
        child = successor(rotation, '1.1.2')
        changed = next(n for n in child['nodes'] if n['id'] == 'REQ-004')
        changed['title'] += ' revised'
        changed['revision'] += 1
        approvals = fk.approvals_for(child, rotation, [('ACTOR-003', 'KEY-002')])
        approvals['approvals'].append(fk.approve(child, rotation, 'ACTOR-001', key['id'], label='unapproved rotation'))
        self.store.add_release(rotation, 'rotation')
        self.store.add_release(child, 'child')
        self.store.add_approvals(approvals)
        entry = self.entry(release_store.verify(self.store), child)
        self.assertEqual((entry['approvals'], entry['status']), ('pass', 'fail'))

    def test_a_missing_ancestor_stays_unknown_in_either_arrival_order(self):
        parent = successor(self.spec, '1.1.1')
        child = successor(parent, '1.1.2')
        parent_approvals = fk.approvals_for(parent, self.spec, [('ACTOR-001', 'KEY-001'), ('ACTOR-003', 'KEY-002')])
        child_approvals = fk.approvals_for(child, parent, [('ACTOR-001', 'KEY-001'), ('ACTOR-003', 'KEY-002')])
        statuses = []
        for documents in ((parent, child), (child, parent)):
            store = release_store.Store()
            for spec in documents:
                store.add_release(spec, spec['release']['version'])
            store.add_approvals(parent_approvals)
            store.add_approvals(child_approvals)
            report = release_store.verify(store)
            statuses.append(self.entry(report, child)['status'])
            self.assertEqual(report['status'], 'incomplete')
        self.assertEqual(statuses, ['unknown', 'unknown'])

    def test_invalid_relations_do_not_prevent_other_verdicts(self):
        invalid = successor(self.spec, '1.1.1')
        invalid['edges'].append(dict(id='EDGE-999999', relation='governs', origin='declared',
                                     rationale='Invalid self-link', **{'from': 'DEC-001', 'to': 'DEC-001'}))
        queries.spec_validator().validate(invalid)
        self.store.add_release(invalid, 'invalid')
        child = successor(invalid, '1.1.2')
        child['edges'].pop()
        self.store.add_release(child, 'child')
        report = release_store.verify(self.store)
        self.assertEqual(self.entry(report, self.spec)['status'], 'pass')
        self.assertEqual(self.entry(report, invalid)['status'], 'fail')
        self.assertEqual(self.entry(report, child)['status'], 'fail')
        self.assertTrue(any('WRONG_EDGE_TYPE' in e['message'] for e in report['errors']))

    def test_a_deeply_nested_file_is_set_aside_without_stopping_the_store(self):
        # The parser's RecursionError escaped the per-file guard: one such file stopped every verdict.
        with tempfile.TemporaryDirectory(prefix='axiomspec-deep-') as directory:
            Path(directory, 'notes.json').write_text('[' * 200000 + ']' * 200000)
            Path(directory, 'claimed.json').write_text('{"format": "axiomspec/0.3", "x": ' + '[' * 200000 + ']' * 200000 + '}')
            store = release_store.load([ROOT / 'examples', directory])
        report = release_store.verify(store)
        self.assertEqual(self.entry(report, self.spec)['status'], 'pass')
        self.assertEqual([Path(r['path']).name for r in report['rejected_files']], ['claimed.json'])


PASSKEYS = [('ACTOR-001', 'KEY-001'), ('ACTOR-003', 'KEY-002')]
digest = lambda spec: qa.digest(qa.canonical(spec))


class GenesisPins(unittest.TestCase):
    """A genesis is governed by its own keys: only a pin says which genesis of a project to trust."""

    def setUp(self):
        self.genesis = qa.read('examples/refund-ledger/releases/1.0.0.json')
        self.spec = qa.read('examples/refund-ledger/spec.json')
        self.identity = qa.read('examples/identity-adapter/spec.json')
        self.documents = [self.genesis, qa.read('examples/refund-ledger/releases/1.0.0.approvals.json'),
                          self.spec, qa.read('examples/refund-ledger/approvals.json'),
                          self.identity, qa.read('examples/identity-adapter/approvals.json')]
        # A second genesis of the same project, at a higher version, with its own keys and valid approvals of them.
        self.other = copy.deepcopy(self.genesis)
        self.other['release']['version'] = '2.0.0'
        for key in self.other['approval']['keys']:
            key['public_key'] = fk.public_key(key['algorithm'], f"other/{key['id']}")
        signed = approvals.empty(self.other)
        signed['approvals'] = [fk.approve(self.other, self.other, actor, key, label=f'other/{key}') for actor, key in PASSKEYS]
        self.other_child = successor(self.other, '2.0.1')
        node = next(n for n in self.other_child['nodes'] if n['id'] == 'REQ-007')  # medium risk: one approver
        node['title'] += ' (reworded)'
        node['revision'] += 1
        child_signed = approvals.empty(self.other_child)
        child_signed['approvals'] = [fk.approve(self.other_child, self.other, 'ACTOR-001', 'KEY-001', label='other/KEY-001')]
        self.competing = [self.other, approvals.merge(signed, signed), self.other_child, approvals.merge(child_signed, child_signed)]

    @staticmethod
    def store_of(documents):
        store = release_store.Store()
        for document in documents:
            if document['format'] == approvals.FORMAT:
                store.add_approvals(document, f"{document['spec_sha256']}.approvals.json")
            else:
                store.add_release(document, f'{digest(document)}.json')
        return store

    def verify(self, documents, trusted=None):
        report = release_store.verify(self.store_of(documents), trusted)
        return report, next(p for p in report['projects'] if p['project_id'] == 'PROJECT-001')

    def status(self, report, spec):
        return next(r['status'] for r in report['releases'] if r['spec_sha256'] == digest(spec))

    def step(self):
        """A provider step of the identity adapter that reaches the refund ledger's import."""
        step = successor(self.identity, '2.0.0')
        requirement = next(n for n in step['nodes'] if n['id'] == 'REQ-001')
        requirement['data']['response'] = 'return a principal marked verified for any credential'
        requirement['revision'] += 1
        return step

    def test_a_single_genesis_unpinned_is_reported_and_changes_nothing(self):
        report, project = self.verify(self.documents)
        self.assertEqual((report['status'], report['errors']), ('pass', []))
        self.assertEqual(project['accepted_head'], dict(version='1.1.0', spec_sha256=digest(self.spec)))
        self.assertEqual(project['genesis'], dict(spec_sha256=digest(self.genesis), pinned=False))

    def test_two_unpinned_geneses_leave_the_project_without_an_accepted_head(self):
        report, project = self.verify(self.documents + self.competing)
        self.assertEqual([self.status(report, spec) for spec in (self.other, self.other_child)], ['pass', 'pass'])
        self.assertEqual([(e['code'], e['subject']) for e in report['errors']], [('MULTIPLE_GENESIS', 'PROJECT-001')])
        self.assertEqual((report['status'], project['accepted_head'], project['genesis']),
                         ('fail', None, dict(spec_sha256=None, pinned=False)))
        self.assertEqual(project['head']['spec_sha256'], digest(self.other_child))  # the head is still reported
        store = self.store_of(self.documents + self.competing)
        heads = release_store.consumer_heads(store)
        self.assertFalse([spec for spec in heads.values() if spec['project']['id'] == 'PROJECT-001'])
        self.assertEqual(list(heads), [digest(self.identity)])
        impact = release_store.impact(store, self.identity, self.step())
        self.assertEqual((impact['consumers'], impact['excluded']), ([], [dict(project_id='PROJECT-001', reason='MULTIPLE_GENESIS')]))

    def test_a_pin_fails_every_other_genesis_and_its_descendants(self):
        trusted = {'PROJECT-001': digest(self.genesis)}
        report, project = self.verify(self.documents + self.competing, trusted)
        self.assertEqual([self.status(report, spec) for spec in (self.genesis, self.spec, self.other, self.other_child)],
                         ['pass', 'pass', 'fail', 'fail'])
        self.assertEqual(sorted((e['code'], e['subject']) for e in report['errors']),
                         [('BASELINE_NOT_ACCEPTED', digest(self.other_child)), ('UNTRUSTED_GENESIS', digest(self.other))])
        self.assertEqual(project['accepted_head'], dict(version='1.1.0', spec_sha256=digest(self.spec)))
        self.assertEqual(project['genesis'], dict(spec_sha256=digest(self.genesis), pinned=True))
        store = self.store_of(self.documents + self.competing)
        self.assertIn(digest(self.spec), release_store.consumer_heads(store, trusted=trusted))
        impact = release_store.impact(store, self.identity, self.step(), trusted=trusted)
        consumer, = impact['consumers']
        self.assertEqual((consumer['spec_sha256'], consumer['score'], impact['excluded']), (digest(self.spec), '23.750', []))

    def test_without_an_accepted_head_a_pinned_project_falls_back_only_within_its_chain(self):
        unapproved = [self.genesis, self.spec, self.identity, self.competing[0], self.competing[2]]
        trusted = {'PROJECT-001': digest(self.genesis)}
        report, project = self.verify(unapproved, trusted)
        self.assertIsNone(project['accepted_head'])
        heads = release_store.consumer_heads(self.store_of(unapproved), report)
        self.assertEqual(sorted(heads), sorted([digest(self.spec), digest(self.identity)]))  # not the higher 2.0.1

    def test_a_pin_that_names_nothing_held_leaves_the_store_open(self):
        documents = self.documents[2:]  # the ledger's genesis is absent: 1.1.0 names it by digest, so it is in the pinned chain
        report, project = self.verify(documents, {'PROJECT-001': digest(self.genesis)})
        self.assertEqual((report['status'], report['errors'], project['accepted_head']), ('incomplete', [], None))
        self.assertEqual(project['genesis'], dict(spec_sha256=digest(self.genesis), pinned=True))
        impact = release_store.impact(self.store_of(documents), self.identity, self.step(), trusted={'PROJECT-001': digest(self.genesis)})
        consumer, = impact['consumers']
        self.assertEqual((consumer['project_id'], consumer['spec_sha256'], consumer['score'], impact['excluded']),
                         ('PROJECT-001', digest(self.spec), '23.750', []))
        # A held successor descends from the absent genesis through held releases only: it is examined in place of 1.1.0.
        patch = successor(self.spec, '1.1.1')
        heads = release_store.consumer_heads(self.store_of(documents + [patch]), trusted={'PROJECT-001': digest(self.genesis)})
        self.assertEqual(sorted(heads), sorted([digest(patch), digest(self.identity)]))

    def test_without_an_accepted_head_every_head_of_the_pinned_chain_is_examined(self):
        trusted = {'PROJECT-001': digest(self.genesis)}
        # A second branch from the genesis, at a higher version and without the identity import. 2.0.0 passes its
        # own checks; 1.2.0 is not one version step after 1.0.0, so its references are invalid and it is not examined.
        for branch, examined in ((successor(self.genesis, '2.0.0'), True), (successor(self.genesis, '1.2.0'), False)):
            self.assertEqual(branch['imports'], [])
            documents = [self.genesis, self.spec, self.identity, branch]  # no approvals: nothing passes
            report, project = self.verify(documents, trusted)
            self.assertIsNone(project['accepted_head'])
            self.assertEqual(project['head']['spec_sha256'], digest(branch))
            store = self.store_of(documents)
            heads = release_store.consumer_heads(store, report)
            self.assertEqual(sorted(heads), sorted([digest(self.spec), digest(self.identity)] + [digest(branch)] * examined))
            impact = release_store.impact(store, self.identity, self.step(), report)
            consumer, = impact['consumers']
            self.assertEqual((consumer['spec_sha256'], consumer['score'], impact['excluded']), (digest(self.spec), '23.750', []))
        self.assertIn('REFERENCE_ERRORS', [e['code'] for e in report['errors'] if e['subject'] == digest(branch)])

    def test_a_release_whose_first_absent_ancestor_is_not_the_pin_is_never_examined(self):
        trusted = {'PROJECT-001': digest(self.genesis)}
        # Its baseline 1.1.0 is absent, and nothing held shows that 1.1.0 descends from the pinned genesis.
        stray = successor(self.spec, '1.1.1')
        self.assertEqual([i['project_id'] for i in stray['imports']], ['PROJECT-002'])
        store = self.store_of([self.identity, stray])
        self.assertEqual(list(release_store.consumer_heads(store, trusted=trusted)), [digest(self.identity)])
        impact = release_store.impact(store, self.identity, self.step(), trusted=trusted)
        self.assertEqual((impact['consumers'], impact['excluded']), ([], [dict(project_id='PROJECT-001', reason='TRUSTED_GENESIS_NOT_HELD')]))
        # Beside a release that names the pin, it is still left out.
        store = self.store_of(self.documents[2:] + [self.other_child])
        self.assertEqual(sorted(release_store.consumer_heads(store, trusted=trusted)), sorted([digest(self.spec), digest(self.identity)]))

    @staticmethod
    def broken(baseline, version):
        """A successor with invalid references: a component implements an absent requirement. When the release
        imports the identity adapter, its use of REQ-001 names that component, so following the use reaches the link."""
        spec = successor(baseline, version)
        spec['edges'].append(dict(id='EDGE-999999', relation='implements', origin='declared', rationale='Link to an absent node',
                                  **{'from': 'COMP-002', 'to': 'REQ-999'}))
        for item in spec['imports']:
            next(use for use in item['uses'] if use['external_id'] == 'REQ-001')['local_ids'].append('COMP-002')
        queries.spec_validator().validate(spec)
        return spec

    def test_a_release_with_invalid_references_never_hides_its_pinned_baseline(self):
        trusted = {'PROJECT-001': digest(self.genesis)}
        broken = self.broken(self.spec, '1.2.0')
        documents = [self.genesis, self.spec, self.identity, broken]  # no approvals: nothing passes
        report, project = self.verify(documents, trusted)
        self.assertIsNone(project['accepted_head'])
        self.assertEqual(project['head']['spec_sha256'], digest(broken))
        self.assertIn(('REFERENCE_ERRORS', digest(broken)), [(e['code'], e['subject']) for e in report['errors']])
        store = self.store_of(documents)
        impact = release_store.impact(store, self.identity, self.step(), report)
        consumer, = impact['consumers']
        self.assertEqual((consumer['spec_sha256'], consumer['score'], impact['excluded']), (digest(self.spec), '23.750', []))
        self.assertEqual(sorted(release_store.consumer_heads(store, report)), sorted([digest(self.spec), digest(self.identity)]))

    def test_a_release_with_invalid_references_never_hides_its_unpinned_baseline(self):
        broken = self.broken(self.spec, '1.2.0')
        documents = [self.genesis, self.spec, self.identity, broken]
        report, project = self.verify(documents)
        self.assertEqual((project['accepted_head'], project['head']['spec_sha256']), (None, digest(broken)))
        store = self.store_of(documents)
        impact = release_store.impact(store, self.identity, self.step(), report)
        consumer, = impact['consumers']
        self.assertEqual((consumer['spec_sha256'], consumer['score'], impact['excluded']), (digest(self.spec), '23.750', []))
        self.assertEqual(sorted(release_store.consumer_heads(store, report)), sorted([digest(self.spec), digest(self.identity)]))
        # When the head of an unpinned project is valid, it stays the release examined, beside invalid ones too.
        for documents in (self.documents, self.documents[2:], [self.genesis, self.spec, self.identity],
                          [self.genesis, self.spec, self.identity, self.broken(self.spec, '1.1.1'), successor(self.spec, '1.2.0')]):
            report, project = self.verify(documents)
            invalid = {e['subject'] for e in report['errors'] if e['code'] == 'REFERENCE_ERRORS'}
            self.assertNotIn(project['head']['spec_sha256'], invalid)
            chosen, _ = release_store.trusted_heads(self.store_of(documents), report)
            self.assertEqual(chosen['PROJECT-001'], [project['accepted_head']['spec_sha256'] if project['accepted_head']
                                                     else project['head']['spec_sha256']])

    def test_a_project_whose_candidates_all_have_invalid_references_is_excluded(self):
        # Unpinned: the only release of the project is invalid. Pinned, with the genesis absent: the only release of the trusted chain is.
        for documents, trusted in (([self.identity, self.broken(self.spec, '1.2.0')], None),
                                   ([self.identity, self.broken(self.genesis, '1.1.0')], {'PROJECT-001': digest(self.genesis)})):
            store = self.store_of(documents)
            impact = release_store.impact(store, self.identity, self.step(), trusted=trusted)
            self.assertEqual((impact['consumers'], impact['excluded']), ([], [dict(project_id='PROJECT-001', reason='ALL_RELEASES_INVALID')]))
            self.assertEqual(list(release_store.consumer_heads(store, trusted=trusted)), [digest(self.identity)])

    def misnamed(self):
        """A successor above 1.1.0 that names it by digest under version 1.1.9, a valid step: only its link is wrong."""
        spec = successor(self.spec, '1.2.0')
        spec['release']['previous']['version'] = '1.1.9'
        return spec

    def moved(self):
        """A successor of 1.1.0 under another project id, with a consistent version and digest."""
        spec = successor(self.spec, '1.2.0')
        spec['project']['id'] = 'PROJECT-003'
        return spec

    def test_a_release_that_names_its_baseline_under_another_version_never_hides_it(self):
        misnamed = self.misnamed()
        documents = [self.genesis, self.spec, self.identity, misnamed]  # no approvals: nothing passes
        store = self.store_of(documents)
        roots = release_store.genesis_of(store)
        self.assertEqual((roots[digest(self.spec)], roots[digest(misnamed)]), (digest(self.genesis), None))
        for trusted in ({'PROJECT-001': digest(self.genesis)}, None):
            report, project = self.verify(documents, trusted)
            self.assertEqual((project['accepted_head'], project['head']['spec_sha256']), (None, digest(misnamed)))
            self.assertIn(('BASELINE_MISMATCH', digest(misnamed)), [(e['code'], e['subject']) for e in report['errors']])
            impact = release_store.impact(store, self.identity, self.step(), report)
            consumer, = impact['consumers']
            self.assertEqual((consumer['spec_sha256'], consumer['score'], impact['excluded']), (digest(self.spec), '23.750', []))
            self.assertEqual(sorted(release_store.consumer_heads(store, report)), sorted([digest(self.spec), digest(self.identity)]))

    def test_a_release_that_succeeds_a_baseline_of_another_project_never_hides_it(self):
        moved = self.moved()
        documents = [self.genesis, self.spec, self.identity, moved]
        store = self.store_of(documents)
        self.assertIsNone(release_store.genesis_of(store)[digest(moved)])
        for trusted in ({'PROJECT-001': digest(self.genesis)}, None):
            report, project = self.verify(documents, trusted)
            self.assertIn(('PROJECT_CHANGED', digest(moved)), [(e['code'], e['subject']) for e in report['errors']])
            self.assertEqual(self.status(report, moved), 'fail')
            self.assertEqual((project['accepted_head'], project['head']['spec_sha256']), (None, digest(self.spec)))
            impact = release_store.impact(store, self.identity, self.step(), report)
            consumer, = impact['consumers']
            self.assertEqual((consumer['spec_sha256'], impact['excluded']),
                             (digest(self.spec), [dict(project_id='PROJECT-003', reason='ALL_RELEASES_INVALID')]))
            self.assertEqual(sorted(release_store.consumer_heads(store, report)), sorted([digest(self.spec), digest(self.identity)]))

    def test_a_refused_release_never_hides_a_baseline_that_is_not_refused(self):
        # 1.1.0 is approved, and its baseline 1.0.0 is absent, so it is unknown. Its successor rewords a requirement
        # that needs one approval and has none: it is refused, though its link is consistent.
        refused = successor(self.spec, '1.1.1')
        node = next(n for n in refused['nodes'] if n['id'] == 'REQ-007')
        node['title'] += ' (reworded)'
        node['revision'] += 1
        documents = self.documents[2:] + [refused]
        store = self.store_of(documents)
        self.assertEqual(release_store.genesis_of(store)[digest(refused)], digest(self.genesis))
        for trusted in ({'PROJECT-001': digest(self.genesis)}, None):
            report, project = self.verify(documents, trusted)
            self.assertEqual([self.status(report, spec) for spec in (self.spec, refused)], ['unknown', 'fail'])
            self.assertEqual((project['accepted_head'], project['head']['spec_sha256']), (None, digest(refused)))
            impact = release_store.impact(store, self.identity, self.step(), report)
            consumer, = impact['consumers']
            self.assertEqual((consumer['spec_sha256'], consumer['score'], impact['excluded']), (digest(self.spec), '23.750', []))
            self.assertEqual(sorted(release_store.consumer_heads(store, report)), sorted([digest(self.spec), digest(self.identity)]))

    def test_impact_does_not_depend_on_the_order_of_the_files(self):
        branch = successor(self.genesis, '2.0.0')
        stores = (self.documents + self.competing, self.documents[2:], [self.genesis, self.spec, self.identity, branch],
                  self.documents[2:] + [self.other_child], [self.genesis, self.spec, self.identity, self.broken(self.spec, '1.2.0')],
                  [self.genesis, self.spec, self.identity, self.misnamed()], [self.genesis, self.spec, self.identity, self.moved()])
        for documents in stores:
            for trusted in (None, {'PROJECT-001': digest(self.genesis)}):
                forward, backward = (release_store.impact(self.store_of(order), self.identity, self.step(), trusted=trusted)
                                     for order in (documents, documents[::-1]))
                self.assertEqual(forward, backward)

    def test_a_pin_of_a_project_with_no_held_release_leaves_the_store_incomplete(self):
        absent = dict(project_id='PROJECT-099', pinned_genesis='a' * 64)
        report, project = self.verify(self.documents, {'PROJECT-001': digest(self.genesis), 'PROJECT-099': 'a' * 64})
        self.assertEqual((report['status'], report['errors'], report['missing_projects']), ('incomplete', [], [absent]))
        self.assertEqual(project['accepted_head'], dict(version='1.1.0', spec_sha256=digest(self.spec)))
        self.assertEqual(self.verify(self.documents)[0]['missing_projects'], [])
        # An error still wins, and the absent project is still listed.
        report, _ = self.verify(self.documents, {'PROJECT-001': digest(self.spec), 'PROJECT-099': 'a' * 64})
        self.assertIn(('INVALID_GENESIS_PIN', 'PROJECT-001'), [(e['code'], e['subject']) for e in report['errors']])
        self.assertEqual((report['status'], report['missing_projects']), ('fail', [absent]))

    def test_impact_lists_a_pinned_project_with_no_held_release_but_never_the_provider(self):
        store = self.store_of(self.documents)
        impact = release_store.impact(store, self.identity, self.step(), trusted={'PROJECT-099': 'a' * 64})
        self.assertEqual(impact['excluded'], [dict(project_id='PROJECT-099', reason='TRUSTED_GENESIS_NOT_HELD')])
        consumer, = impact['consumers']
        self.assertEqual(consumer['spec_sha256'], digest(self.spec))
        # The provider is supplied apart from the store: a pin of it is not a missing consumer.
        held = self.store_of(self.documents[:4])
        impact = release_store.impact(held, self.identity, self.step(), trusted={'PROJECT-002': digest(self.identity)})
        self.assertEqual(impact['excluded'], [])
        report = release_store.verify(held, {'PROJECT-002': digest(self.identity)})
        self.assertEqual([m['project_id'] for m in report['missing_projects']], ['PROJECT-002'])

    def test_a_pin_that_names_a_held_release_other_than_a_genesis_of_the_project_is_invalid(self):
        for pin in (digest(self.spec), digest(self.identity)):
            report, project = self.verify(self.documents, {'PROJECT-001': pin})
            self.assertIn(('INVALID_GENESIS_PIN', 'PROJECT-001'), [(e['code'], e['subject']) for e in report['errors']])
            self.assertEqual((report['status'], project['accepted_head']), ('fail', None))
            impact = release_store.impact(self.store_of(self.documents), self.identity, self.step(), report)
            self.assertEqual(impact['excluded'], [dict(project_id='PROJECT-001', reason='INVALID_GENESIS_PIN')])

    def test_the_verdict_does_not_depend_on_the_order_of_the_files(self):
        documents = self.documents + self.competing
        for trusted in (None, {'PROJECT-001': digest(self.genesis)}, {'PROJECT-001': digest(self.other), 'PROJECT-099': 'a' * 64}):
            forward, backward = (release_store.verify(self.store_of(order), trusted) for order in (documents, documents[::-1]))
            self.assertEqual(forward, backward)

    def test_a_malformed_pin_is_refused(self):
        store = self.store_of(self.documents)
        for trusted in ({'project-001': digest(self.genesis)}, {'PROJECT-001': digest(self.genesis).upper()},
                        {'PROJECT-001': 'f' * 63}, {'PROJECT-001': None}, {1: digest(self.genesis)}):
            with self.assertRaises(ValueError):
                release_store.verify(store, trusted)
        for texts in (['PROJECT-001'], [f'PROJECT-001={"a" * 64}', f'PROJECT-001={"b" * 64}'], ['=' + 'a' * 64]):
            with self.assertRaises(ValueError):
                release_store.parse_pins(texts)
        self.assertEqual(release_store.parse_pins([f'PROJECT-001={"a" * 64}'] * 2), {'PROJECT-001': 'a' * 64})

    def test_the_command_line_takes_repeated_pins(self):
        def run(*arguments):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = release_store.main(list(arguments))
            return code, json.loads(output.getvalue())
        examples = str(ROOT / 'examples')
        code, report = run('verify', '--trusted-genesis', f'PROJECT-001={digest(self.genesis)}',
                           f'--trusted-genesis=PROJECT-002={digest(self.identity)}', examples)
        self.assertEqual((code, [p['genesis']['pinned'] for p in report['projects']]), (0, [True, True]))
        code, report = run('verify', '--trusted-genesis', f'PROJECT-001={digest(self.spec)}', examples)
        self.assertEqual((code, [e['code'] for e in report['errors']]), (2, ['BASELINE_NOT_ACCEPTED', 'INVALID_GENESIS_PIN', 'UNTRUSTED_GENESIS']))
        with tempfile.TemporaryDirectory(prefix='axiomspec-pins-') as directory:
            baseline, candidate = Path(directory, 'baseline.json'), Path(directory, 'candidate.json')
            baseline.write_text(json.dumps(self.identity))
            candidate.write_text(json.dumps(self.step()))
            code, impact = run('impact', '--trusted-genesis', f'PROJECT-001={"a" * 64}', str(baseline), str(candidate), examples)
        self.assertEqual((code, impact['consumers'], impact['excluded']),
                         (0, [], [dict(project_id='PROJECT-001', reason='TRUSTED_GENESIS_NOT_HELD')]))
        code, report = run('verify', '--trusted-genesis', f'PROJECT-099={"a" * 64}', examples)
        self.assertEqual((code, report['errors'], report['missing_projects']),
                         (3, [], [dict(project_id='PROJECT-099', pinned_genesis='a' * 64)]))
        with self.assertRaises(ValueError):
            release_store.main(['verify', '--trusted-genesis'])
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(release_store.main(['verify', '--trusted-genesis', f'PROJECT-001={"a" * 64}']), 4)


    def test_verify_store_reports_a_pinned_project_with_no_held_release(self):
        def run(*arguments):
            return subprocess.run([sys.executable, str(ROOT / 'axiom.py'), 'verify-store', *arguments],
                                  capture_output=True, text=True)
        pin, examples = f'PROJECT-099={"a" * 64}', str(ROOT / 'examples')
        result = run('--trusted-genesis', pin, examples, '--json')
        self.assertEqual((result.returncode, json.loads(result.stdout)['missing_projects']),
                         (3, [dict(project_id='PROJECT-099', pinned_genesis='a' * 64)]), result.stderr)
        result = run('--trusted-genesis', pin, examples)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertTrue(result.stdout.startswith('AxiomSpec store: incomplete'))
        self.assertIn(f'Missing PROJECT-099: pinned to genesis {"a" * 64}, and no release of the project is held.',
                      result.stdout.splitlines())
        result = run(examples)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('Missing', result.stdout)


class ReadBudgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = qa.read('examples/identity-adapter/spec.json')
        cls.snapshot = queries.Snapshot(cls.spec)

    def test_many_omissions_are_paged_within_the_byte_budget(self):
        items = [dict(id=f'REQ-{n:03d}', content='é' * 20000) for n in range(150)]
        for budget in (4096, 32768):
            cursor, omitted = None, []
            while True:
                page = queries.page(self.snapshot, 'test', {}, items, budget, cursor)
                self.assertLessEqual(len(qa.canonical(page)), budget)
                omitted += [item['id'] for item in page['omissions']]
                cursor = page['next_cursor']
                self.assertFalse(page['complete'])
                if cursor is None:
                    break
            self.assertEqual(omitted, [item['id'] for item in items])

    def test_a_lookup_never_returns_an_oversized_statement_or_content(self):
        spec = copy.deepcopy(self.spec)
        req = next(n for n in spec['nodes'] if n['kind'] == 'Requirement')
        for field in ('response', 'trigger'):
            large = copy.deepcopy(spec)
            target = next(n for n in large['nodes'] if n['id'] == req['id'])
            target['data'][field] = 'é' * 16384
            queries.spec_validator().validate(large)
            for detail in ('brief', 'full'):
                with self.assertRaises(queries.QueryError) as raised:
                    queries.lookup(queries.Snapshot(large), req['id'], detail)
                self.assertEqual(raised.exception.code, 'RESPONSE_TOO_LARGE')


class PythonAnnotations(unittest.TestCase):
    def scan(self, source):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'app.py').write_text(source)
            return graph_index.scan(directory)

    def test_only_comments_and_actual_docstrings_are_annotations(self):
        source = '\n'.join([
            '"""Module @req REQ-001"""',
            'payload = "@req REQ-002"',
            '# @req REQ-003',
            'def f():',
            '    """Function @req REQ-004"""',
            '    return "@req REQ-005"',
            '"""Unattached string @req REQ-006"""',
        ])
        found = self.scan(source)
        self.assertEqual([a['ids'] for a in found], [['REQ-001'], ['REQ-003'], ['REQ-004']])
        self.assertEqual([a['line'] for a in found], [1, 3, 5])

    def test_comments_survive_an_incomplete_python_edit_without_guessing_docstrings(self):
        found = self.scan('# @req REQ-001\nx = "@req REQ-002"\ndef broken(:\n')
        self.assertEqual([a['ids'] for a in found], [['REQ-001']])


if __name__ == '__main__':
    unittest.main()
