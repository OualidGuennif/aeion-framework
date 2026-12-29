"""The standalone checker and Markdown generator on user-supplied files."""
import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'qa')]
import axiom  # noqa: E402
import check_package as qa  # noqa: E402
import run_checks  # noqa: E402
import spec_parts  # noqa: E402
import release_diff  # noqa: E402
import release_store  # noqa: E402
import rule_list  # noqa: E402

RULES = """# Shop

Sells lamps.

1. A paid order is never deleted. The accounts need it
   for ten years.
2. The discounts of one order never add up to more than 30 percent.

## Privacy

4. The log names a customer by number, never by "name" or é-mail.
"""


class SpecTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = qa.read('examples/refund-ledger/spec.json')

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='axiomspec-cli-')
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.path = self.root / 'spec.json'
        self.path.write_bytes(qa.canonical(self.spec))

    def run_cli(self, *arguments):
        return subprocess.run([sys.executable, str(ROOT / 'axiom.py'), *map(str, arguments)],
                              cwd=self.root, capture_output=True, text=True)

    def test_check_is_read_only_and_works_from_another_directory(self):
        before = self.path.read_bytes()
        result = self.run_cli('check', self.path, '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report['status'], report['spec_sha256']), ('pass', qa.digest(before)))
        self.assertEqual(report['scope'], 'structure_and_references')
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [self.path])
        self.assertIn('Does not establish product readiness', ' '.join(report['limitations']))

    def test_invalid_json_has_a_machine_readable_error(self):
        for raw in (b'{"format":1,"format":2}', b'{"number":1.5}', b'{"x":"\\ud800"}'):
            self.path.write_bytes(raw)
            result = self.run_cli('check', self.path, '--json')
            self.assertEqual(result.returncode, 4)
            self.assertEqual(json.loads(result.stdout)['status'], 'error')
            self.assertNotIn('Traceback', result.stderr)

    def test_schema_and_reference_errors_are_distinct(self):
        spec = copy.deepcopy(self.spec)
        del spec['project']['owner']
        report = axiom.check(spec)
        self.assertEqual(report['status'], 'fail')
        self.assertTrue(report['schema_errors'])
        self.assertEqual(report['reference_errors'], [])
        spec = copy.deepcopy(self.spec)
        spec['edges'][0]['to'] = 'REQ-999999'
        self.path.write_bytes(qa.canonical(spec))
        result = self.run_cli('check', self.path, '--json')
        report = json.loads(result.stdout)
        self.assertEqual((result.returncode, report['schema_errors']), (2, []))
        self.assertIn('UNKNOWN_TARGET', report['reference_errors'])

    def test_unsupported_environment_shapes_are_reported(self):
        spec = copy.deepcopy(self.spec)
        spec['environments'][0]['schema']['$ref'] = 'https://example.invalid/schema'
        report = axiom.check(spec)
        self.assertEqual(report['status'], 'fail')
        self.assertTrue(any('Unsupported environment keyword' in e['message'] for e in report['schema_errors']))

    def test_malformed_environment_keyword_shapes_are_controlled_failures(self):
        for schema in (dict(type='object', properties=[], additionalProperties=False),
                       dict(type='array', maxItems=2),
                       dict(type='object', properties={'x': True}, required=['x'], additionalProperties=False)):
            with self.subTest(schema=schema):
                spec = copy.deepcopy(self.spec)
                spec['environments'][0]['schema'] = schema
                self.assertEqual(axiom.check(spec)['status'], 'fail')
                self.assertIn('INVALID_ENVIRONMENT_SCHEMA', qa.reference_errors(spec))

    def test_dense_invalid_input_keeps_the_exact_count_and_only_fifty_sorted_diagnostics(self):
        report = axiom.check(dict(self.spec, nodes=[0] * 2000))
        self.assertEqual((report['status'], report['schema_error_count'], len(report['schema_errors'])), ('fail', 2000, 50))
        self.assertEqual([e['pointer'] for e in report['schema_errors']],
                         sorted(f'/nodes/{i}' for i in range(2000))[:50])

    def test_parts_are_checked_and_rendered_like_the_single_file(self):
        manifest = spec_parts.write(self.spec, self.root / 'parts', budget=30000)
        self.assertEqual(axiom.load_spec(manifest), self.spec)
        result = self.run_cli('check', manifest, '--json')
        self.assertEqual((result.returncode, json.loads(result.stdout)['spec_sha256']),
                         (0, qa.digest(qa.canonical(self.spec))))
        self.assertEqual(self.run_cli('markdown', manifest).stdout, self.run_cli('markdown', self.path).stdout)

    def test_malformed_parts_keep_machine_readable_errors(self):
        part = self.root / 'part.json'
        manifest = self.root / 'manifest.json'
        for payload in (0, [], dict(format=spec_parts.PART, fields=[], items={}),
                        dict(format=spec_parts.PART, fields={}, items=[])):
            with self.subTest(part=payload):
                part.write_bytes(qa.canonical(payload))
                manifest.write_text(json.dumps(dict(format=spec_parts.MANIFEST, spec_sha256='0' * 64,
                    parts=[dict(path=part.name, sha256=qa.digest(part.read_bytes()))])))
                result = self.run_cli('check', manifest, '--json')
                self.assertEqual(result.returncode, 4)
                self.assertEqual(json.loads(result.stdout)['status'], 'error')
                self.assertNotIn('Traceback', result.stderr)
        for entry in (None, {}, dict(path=0, sha256='0' * 64)):
            with self.subTest(entry=entry):
                manifest.write_text(json.dumps(dict(format=spec_parts.MANIFEST, spec_sha256='0' * 64, parts=[entry])))
                result = self.run_cli('check', manifest, '--json')
                self.assertEqual(result.returncode, 4)
                self.assertEqual(json.loads(result.stdout)['status'], 'error')

    def test_markdown_covers_the_model_and_uses_resolving_internal_links(self):
        result = self.run_cli('markdown', self.path)
        self.assertEqual(result.returncode, 0, result.stderr)
        for node in self.spec['nodes']:
            self.assertIn(f"### {node['id']}\n", result.stdout)
        for section in ('Bindings', 'Imports', 'Environments', 'Relationships', 'Open decisions'):
            self.assertIn('## ' + section, result.stdout)
        anchors = set(re.findall(r'^### ([A-Z][A-Z0-9_]*-[0-9]+)$', result.stdout, re.M))
        for target in re.findall(r'\]\(#([a-z0-9_-]+)\)', result.stdout):
            self.assertIn(target.upper(), anchors)
        self.assertIn('No signature verification was run', result.stdout)
        self.assertIn(qa.digest(qa.canonical(self.spec)), result.stdout)

    def test_generation_is_deterministic_under_record_reordering(self):
        spec = copy.deepcopy(self.spec)
        for section in ('nodes', 'edges', 'bindings', 'sources'):
            spec[section].reverse()
        first = axiom.markdown(self.spec, axiom.check(self.spec))
        report = axiom.check(spec)
        second = axiom.markdown(spec, report)
        # Reordering changes canonical identity; the reading order itself stays fixed.
        self.assertEqual(second.replace(report['spec_sha256'], qa.digest(qa.canonical(self.spec))), first)

    def test_source_text_cannot_inject_links_html_or_a_fence_end(self):
        spec = copy.deepcopy(self.spec)
        req = next(n for n in spec['nodes'] if n['kind'] == 'Requirement')
        req['data']['response'] = '<script>alert(1)</script> ![image](https://example.invalid)'
        decision = next(n for n in spec['nodes'] if n['kind'] == 'Decision')
        decision['data']['options'].append('```\n<script>bad</script>\n```')
        body = axiom.markdown(spec, axiom.check(spec))
        self.assertIn('&lt;script&gt;', body)
        self.assertNotIn('![image](', body)
        self.assertIn('````json', body)

    def test_output_never_overwrites_the_spec_or_an_existing_file(self):
        before = self.path.read_bytes()
        self.assertEqual(self.run_cli('markdown', self.path, '--output', self.path).returncode, 4)
        self.assertEqual(self.path.read_bytes(), before)
        output = self.root / 'spec.md'
        result = self.run_cli('markdown', self.path, '--output', output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.read_text(), self.run_cli('markdown', self.path).stdout)
        self.assertEqual(self.run_cli('markdown', self.path, '--output', output).returncode, 4)

    def test_invalid_input_does_not_create_a_markdown_file(self):
        self.path.write_text('{}')
        output = self.root / 'spec.md'
        result = self.run_cli('markdown', self.path, '--output', output)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(output.exists())

    def test_compare_reuses_g14_and_accepts_parts_from_another_directory(self):
        baseline = ROOT / 'examples/refund-ledger/releases/1.0.0.json'
        expected = release_diff.compare(qa.strict_json(baseline.read_bytes()), self.spec)
        for candidate in (self.path, spec_parts.write(self.spec, self.root / 'parts', budget=30000)):
            result = self.run_cli('compare', baseline, candidate)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), expected)
        before = self.path.read_bytes()
        output = self.root / 'comparison.md'
        result = self.run_cli('compare', baseline, self.path, '--format', 'markdown', '--output', output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(output.read_text(), axiom.comparison_markdown(expected))
        self.assertIn('## Changes', output.read_text())
        self.assertIn(expected['risk']['score'], output.read_text())
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.run_cli('compare', baseline, self.path, '--output', self.path).returncode, 4)
        self.assertEqual(self.path.read_bytes(), before)

    def test_compare_failed_checks_and_invalid_inputs_do_not_create_reports(self):
        baseline = ROOT / 'examples/refund-ledger/releases/1.0.0.json'
        failed = copy.deepcopy(self.spec)
        failed['release']['previous']['spec_sha256'] = 'f' * 64
        self.path.write_bytes(qa.canonical(failed))
        result = self.run_cli('compare', baseline, self.path)
        self.assertEqual((result.returncode, json.loads(result.stdout)['status']), (2, 'fail'))
        self.assertIn('BASELINE_MISMATCH', [e['code'] for e in json.loads(result.stdout)['errors']])
        self.path.write_text('{}')
        output = self.root / 'invalid.md'
        result = self.run_cli('compare', baseline, self.path, '--format', 'markdown', '--output', output)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stderr)['status'], 'fail')
        self.assertFalse(output.exists())
        result = self.run_cli('compare', baseline, self.root / 'missing.json')
        self.assertEqual((result.returncode, json.loads(result.stdout)['status']), (4, 'error'))
        self.assertNotIn('Traceback', result.stderr)

    def test_comparison_markdown_escapes_diagnostic_text(self):
        baseline = qa.read('examples/refund-ledger/releases/1.0.0.json')
        report = release_diff.compare(baseline, self.spec)
        report['errors'].append(dict(code='REVIEW', subject_id=None,
                                    message='<script>bad</script> ![image](https://example.invalid) | cell'))
        body = axiom.comparison_markdown(report)
        self.assertIn('&lt;script&gt;', body)
        self.assertNotIn('![image](', body)
        self.assertIn('\\| cell', body)

    def test_verify_store_reuses_the_reference_report_and_writes_nothing(self):
        store = ROOT / 'examples'
        expected = release_store.verify(release_store.load([store]))
        before = self.path.read_bytes()
        result = self.run_cli('verify-store', store, '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), expected)
        result = self.run_cli('verify-store', store)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('AxiomSpec store: pass (3 releases, 2 projects)', result.stdout)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_verify_store_distinguishes_failed_incomplete_and_unreadable_inputs(self):
        result = self.run_cli('verify-store', self.path, '--json')
        self.assertEqual((result.returncode, json.loads(result.stdout)['status']), (3, 'incomplete'))
        result = self.run_cli('verify-store', self.path)
        self.assertEqual(result.returncode, 3)
        self.assertIn('missing: baseline release, approvals, PROJECT-002 1.0.0 (IMP-001)', result.stdout)
        result = self.run_cli('verify-store', ROOT / 'examples/refund-ledger/releases/1.0.0.json', '--json')
        self.assertEqual((result.returncode, json.loads(result.stdout)['status']), (2, 'fail'))
        result = self.run_cli('verify-store', self.root / 'missing', '--json')
        self.assertEqual((result.returncode, json.loads(result.stdout)['status']), (4, 'error'))
        self.assertNotIn('Traceback', result.stderr)
        # A folder with no release verified nothing; it used to pass with exit code 0.
        (self.root / 'empty').mkdir()
        (self.root / 'empty/other.json').write_text('{"x": 1}\n')
        result = self.run_cli('verify-store', self.root / 'empty')
        self.assertEqual(result.returncode, 3)
        self.assertIn('No release file was found under the given paths.', result.stdout)

    def test_new_turns_each_sentence_into_a_requirement(self):
        spec = rule_list.specification(RULES.encode(), 'rules.md')
        self.assertEqual(axiom.check(spec)['status'], 'pass')
        self.assertEqual(spec['project']['name'], 'Shop')
        self.assertEqual(spec['project']['description'], 'Sells lamps.')
        requirements = {node['id']: node for node in spec['nodes'] if node['kind'] == 'Requirement'}
        # The number of a rule is its ID; every word of it is kept, over a line break too.
        self.assertEqual(list(requirements), ['REQ-001', 'REQ-002', 'REQ-004'])
        self.assertEqual(requirements['REQ-001']['title'], 'A paid order is never deleted')
        self.assertEqual(axiom.statement(requirements['REQ-001']),
                         'The Shop shall always keep this rule: A paid order is never deleted. The accounts need it for ten years.')
        self.assertIn('"name" or é-mail', axiom.statement(requirements['REQ-004']))
        self.assertEqual({node['data']['risk'] for node in requirements.values()}, {'critical'})
        self.assertEqual({(edge['from'], edge['to']) for edge in spec['edges']}, {(rule, 'GOAL-001') for rule in requirements})
        self.assertEqual(spec['sources'][0]['capture_sha256'], qa.digest(RULES.encode()))
        # The same list always gives the same file, and one rule is enough.
        self.assertEqual(spec, rule_list.specification(RULES.encode(), 'rules.md'))
        single = rule_list.specification(b'# Shop\n- One rule.\n', 'rules.md')
        self.assertEqual((axiom.check(single)['status'], len(single['nodes'])), ('pass', 2))
        # A long first sentence is cut in the title only.
        long = rule_list.specification(f'# Shop\n- {"word " * 100}end.\n'.encode(), 'rules.md')
        self.assertEqual(axiom.check(long)['status'], 'pass')
        self.assertIn('end.', axiom.statement(long['nodes'][1]))
        # What a file from another machine or a longer document holds: a byte order mark, Windows line ends, a separation.
        for source in (RULES.encode('utf-8-sig'), RULES.replace('\n', '\r\n').encode(), RULES.replace('## Privacy', '---').encode()):
            other = rule_list.specification(source, 'rules.md')
            self.assertEqual((other['nodes'], other['project']), (spec['nodes'], spec['project']))
            self.assertEqual(other['sources'][0]['capture_sha256'], qa.digest(source))
        for rule, title in (('Keep old formats, e.g. PDF. Always.', 'Keep old formats, e.g. PDF'), ('Rule No. 5 holds.', 'Rule No. 5 holds'),
                            ('... then stop.', '... then stop'), ('**Never** below 3.14. *Ever.*', '**Never** below 3.14. *Ever.*')):
            self.assertEqual(rule_list.title(rule), title)

    def test_new_refuses_a_list_it_would_have_to_guess(self):
        for text, reason in (('- A rule.\n', 'name of the project'), ('# Shop\n\nNothing here.\n', 'holds no rule'), ('', 'name of the project'),
                             ('# Shop\n- A rule.\n\nA stray sentence.\n', 'line 4 is neither a rule'),
                             ('# Shop\n1. A.\n1. B.\n', 'lines 2 and 3 are both rule 1'),
                             ('# Shop\n1. A.\n- B.\n', 'line 3: number every rule, or none'),
                             ('# Shop\n- A.\n2. B.\n', 'line 3: number every rule, or none'),
                             ('# Shop\n- A refund needs approval:\n  - by a manager\n', 'line 3 is a point inside a rule'),
                             *((f'# Shop\n- A.\n{line}\n', 'line 3 is unclear') for line in (
                                 '• B.', '– B.', '-B.', 'a) B.', '(2) B.', '2.B.', '| B |', '> B', '```', '-', '*', '===')),
                             ('# Shop\n• B.\n- A.\n', 'line 2 is unclear')):
            with self.subTest(text), self.assertRaisesRegex(ValueError, reason):
                rule_list.specification(text.encode(), 'rules.md')

    def test_new_writes_the_file_and_its_lock_and_preserves_what_exists(self):
        (self.root / 'rules.md').write_text(RULES, encoding='utf-8')
        printed = self.run_cli('new', 'rules.md')
        self.assertEqual((printed.returncode, printed.stderr), (0, ''))
        result = self.run_cli('new', 'rules.md', '--output', 'made/spec.json', '--lock', 'axiom.lock.json', '--project-id', 'PROJECT-007')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('REQ-004', result.stdout)
        made = (self.root / 'made/spec.json').read_bytes()
        spec, lock = json.loads(made), json.loads((self.root / 'axiom.lock.json').read_text())
        self.assertEqual(lock, dict(project_id='PROJECT-007', version='1.0.0', spec_path='made/spec.json',
                                    spec_sha256=qa.digest(qa.canonical(spec))))
        self.assertEqual(json.loads(printed.stdout)['nodes'], spec['nodes'])
        self.assertEqual(spec['sources'][0]['locator'], 'rules.md')
        self.assertEqual(self.run_cli('check', 'made/spec.json').returncode, 0)
        # Neither file is written when one of them exists.
        for arguments in (('--output', 'made/spec.json'), ('--output', 'other.json', '--lock', 'axiom.lock.json')):
            result = self.run_cli('new', 'rules.md', *arguments)
            self.assertEqual(result.returncode, 4)
            self.assertIn('exists and is kept as it is', result.stderr)
        result = self.run_cli('new', 'rules.md', '--output', 'same.json', '--lock', './same.json')
        self.assertEqual((result.returncode, (self.root / 'same.json').exists()), (4, False))
        self.assertFalse((self.root / 'other.json').exists())
        self.assertEqual((self.root / 'made/spec.json').read_bytes(), made)
        self.assertEqual(self.run_cli('new', 'rules.md', '--lock', 'x.json').returncode, 2)
        # A folder of the author's machine never enters the file.
        for path in (self.root / 'rules.md', f'../{self.root.name}/rules.md'):
            self.assertEqual(json.loads(self.run_cli('new', path).stdout)['sources'][0]['locator'], 'rules.md')

    def test_a_reference_fault_names_its_object(self):
        spec = copy.deepcopy(self.spec)
        edge = spec['edges'][0]
        edge['to'] = 'REQ-999'
        spec['nodes'][0]['owner'] = 'ACTOR-999'
        report = axiom.check(spec)
        self.assertIn(dict(code='UNKNOWN_TARGET', subject=edge['id']), report['reference_faults'])
        self.assertIn(dict(code='UNKNOWN_ACTOR', subject=spec['nodes'][0]['id']), report['reference_faults'])
        self.assertEqual(report['reference_errors'], sorted({fault['code'] for fault in report['reference_faults']}))
        self.path.write_bytes(qa.canonical(spec))
        self.assertIn(f"{edge['id']}: UNKNOWN_TARGET\n", self.run_cli('check', self.path).stdout)

    def test_a_dependency_cycle_names_the_rules_of_the_cycle_only(self):
        spec = rule_list.specification(b'# Shop\n- A.\n- B.\n- C.\n- D.\n', 'rules.md')
        for number, (start, end) in enumerate((('REQ-001', 'REQ-002'), ('REQ-002', 'REQ-003'), ('REQ-003', 'REQ-002'), ('REQ-003', 'REQ-004')), 90):
            spec['edges'].append({'id': f'EDGE-{number:03}', 'from': start, 'relation': 'depends_on', 'to': end, 'origin': 'declared',
                                  'rationale': 'A link.'})
        self.assertEqual(axiom.check(spec)['reference_faults'],
                         [dict(code='DEPENDENCY_CYCLE', subject=rule) for rule in ('REQ-002', 'REQ-003')])

    def test_the_cli_is_covered_by_the_regression_input_receipt(self):
        self.assertIn('axiom.py', [row['path'] for row in run_checks.regression_manifest(ROOT)])


if __name__ == '__main__':
    unittest.main()
