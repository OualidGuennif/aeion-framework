"""The diagrams and the local reads of axiom.py: views of a checked file, the same text and answers each time."""
import copy
import html
import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'qa'))
import check_package as qa  # noqa: E402
import diagrams  # noqa: E402
import graph_index  # noqa: E402
import queries  # noqa: E402

LEDGER = ROOT / 'examples/refund-ledger/spec.json'
SPEC = qa.read('examples/refund-ledger/spec.json')


def cli(*arguments, cwd=None):
    return subprocess.run([sys.executable, str(ROOT / 'axiom.py'), *map(str, arguments)], cwd=cwd, capture_output=True, text=True)


class Diagrams(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = SPEC

    def edited(self, edit):
        spec = copy.deepcopy(self.spec)
        edit(spec)
        return spec

    def test_the_order_of_the_file_does_not_change_a_diagram(self):
        def shuffle(spec):
            for section in ('nodes', 'edges', 'environments'):
                random.Random(7).shuffle(spec[section])
        shuffled = self.edited(shuffle)
        for view, only in (('map', None), ('requirement', 'REQ-001'), ('states', None), ('data', None)):
            with self.subTest(view=view):
                self.assertEqual(diagrams.diagram(shuffled, view, only), diagrams.diagram(self.spec, view, only))

    def test_the_map_shows_each_active_goal_requirement_and_component_once(self):
        text = diagrams.diagram(self.spec, 'map')
        for node in self.spec['nodes']:
            if node['kind'] in ('Goal', 'Requirement', 'Component'):
                self.assertEqual(text.count(f"<b>{node['id']}</b>"), node['status'] != 'retired', node['id'])
        self.assertIn('  REQ_001 --> GOAL_001\n', text)

    def test_a_component_or_a_goal_narrows_the_map(self):
        links = diagrams.Links(self.spec)
        component, _, requirement = next(e for e in links.edges if e[1] == 'implements')
        text = diagrams.diagram(self.spec, 'map', component)
        own = {b for a, r, b in links.edges if (a, r) == (component, 'implements')}
        self.assertEqual({r for r in links.of('Requirement') if f'<b>{r}</b>' in text}, own)
        self.assertIn(requirement, own)
        self.assertEqual([c for c in links.of('Component') if f'<b>{c}</b>' in text and not
                          {b for a, r, b in links.edges if (a, r) == (c, 'implements')} & own], [])

    def test_a_goal_that_nothing_satisfies_is_drawn_alone(self):
        def alone(spec):
            spec['nodes'].append(copy.deepcopy(next(n for n in spec['nodes'] if n['kind'] == 'Goal')) | {'id': 'GOAL-900'})
        text = diagrams.diagram(self.edited(alone), 'map', 'GOAL-900')
        self.assertIn('GOAL_900[', text)
        self.assertNotIn('-->', text)

    def test_only_active_tests_are_counted(self):
        def drafts(spec):
            for node in spec['nodes']:
                if node['kind'] == 'TestCase':
                    node['status'] = 'draft'
        self.assertRegex(diagrams.diagram(self.spec, 'map', 'REQ-001'), r'REQ_001\[.*[1-9] tests')
        self.assertRegex(diagrams.diagram(self.edited(drafts), 'map', 'REQ-001'), r'REQ_001\[.*<i>0 tests')

    def test_a_retired_node_is_never_drawn(self):
        def retire(spec):
            next(n for n in spec['nodes'] if n['id'] == 'REQ-002')['status'] = 'retired'
        spec = self.edited(retire)
        self.assertNotIn('REQ-002', diagrams.diagram(spec, 'map'))
        with self.assertRaisesRegex(ValueError, 'REQ-002 is not a node of this specification'):
            diagrams.diagram(spec, 'requirement', 'REQ-002')

    def test_text_from_the_file_cannot_leave_its_label(self):
        def attack(spec):
            for node in spec['nodes']:
                node['title'] = 'a"]:::Core\n  click X "javascript:alert(1)" `b` %%{init: {}}%% <script>'
        spec = self.edited(attack)
        for view, only in (('map', None), ('requirement', 'REQ-001'), ('states', None)):
            text = diagrams.diagram(spec, view, only)
            self.assertNotIn('<script>', text)
            self.assertNotIn('`', text)
            self.assertNotIn('%%', text)
            self.assertFalse([line for line in text.splitlines() if line.strip().startswith('click')], view)
            for line in text.splitlines():
                if '["' in line:
                    self.assertEqual(line.count('"'), 2, line)

    def test_more_than_six_of_one_kind_are_counted_and_not_drawn(self):
        def crowd(spec):
            test = next(n for n in spec['nodes'] if n['kind'] == 'TestCase')
            for number in range(7):
                spec['nodes'].append(dict(copy.deepcopy(test), id=f'TEST-9{number}'))
                spec['edges'].append(dict(spec['edges'][0], id=f'EDGE-9{number}', relation='verifies',
                                          **{'from': f'TEST-9{number}', 'to': 'REQ-006'}))
        text = diagrams.diagram(self.edited(crowd), 'requirement', 'REQ-006')
        self.assertRegex(text, r'\["\d+ TestCases"\]:::Other')
        self.assertNotIn('TEST-90', text)

    def test_two_kinds_behind_one_relation_are_counted_apart(self):
        def crowd(spec):
            for kind, prefix in (('Constraint', 'CON-9'), ('Requirement', 'REQ-9')):
                model = next(n for n in spec['nodes'] if n['kind'] == kind)
                for number in range(7):
                    spec['nodes'].append(dict(copy.deepcopy(model), id=f'{prefix}{number}'))
                    spec['edges'].append(dict(spec['edges'][0], id=f'EDGE-{prefix}{number}', relation='governs',
                                              **{'from': 'DEC-001', 'to': f'{prefix}{number}'}))
        text = diagrams.diagram(self.edited(crowd), 'requirement', 'DEC-001')
        self.assertRegex(text, r'\["\d+ Constraints"\]')
        self.assertRegex(text, r'\["\d+ Requirements"\]')

    def test_two_fields_with_one_mermaid_name_stay_two_classes(self):
        inner = {'type': 'object', 'properties': {'x': {'type': 'string'}}}
        spec = self.edited(lambda spec: spec['environments'][0]['schema']['properties'].update({'a-b': inner, 'a_b': inner}))
        text = diagrams.diagram(spec, 'data', 'ENV-001')
        self.assertIn('class ENV_001_a_b["a-b"]', text)
        self.assertIn('class ENV_001_a_b_["a_b"]', text)

    def test_the_states_follow_the_declared_transitions(self):
        text = diagrams.diagram(self.spec, 'states')
        steps = sum(len(n['data']['transitions']) for n in self.spec['nodes'] if n['kind'] == 'StateModel')
        self.assertEqual(sum(' --> ' in line and '[*]' not in line for line in text.splitlines()), steps)

    def test_a_transition_label_keeps_its_whole_text(self):
        """In a state diagram `;` ends an unquoted label: the only ones left are those that end an entity code of Mermaid."""
        code = re.compile(r'#(\d+|[a-z]+);')
        decoded = lambda text: code.sub(lambda m: chr(int(m[1])) if m[1].isdigit() else html.unescape(f'&{m[1]};'), text)
        events = {event: event for event in ('reserve; record', 'a & b', 'a < b', 'a > b', 'say "go"', 'issue #59', ';', '#59;', '&lt;',
                                             '#amp; &amp; <b>"x";</b> #')}
        events['one: two; three'] = 'one  two; three'
        # The limit counts the characters of the text, so a code is written whole or not at all.
        events |= {'x' * n + ';&' + 'y' * 20: ('x' * n + ';&' + 'y' * 20)[:59] + '…' for n in range(52, 62)}
        for event, expected in events.items():
            for guard in ('CON-002', None):
                def edit(spec):
                    model = next(n for n in spec['nodes'] if n['kind'] == 'StateModel')
                    model['data']['transitions'][0].update(event=event, guard_id=guard)
                with self.subTest(event=event, guard=guard):
                    line = next(line for line in diagrams.diagram(self.edited(edit), 'states').splitlines() if '_0 --> MODEL_001_1: ' in line)
                    text = line.split(': ', 1)[1]
                    self.assertNotIn(';', code.sub('', text))
                    self.assertEqual(decoded(text), expected + (f' [{guard}]' if guard else ''))

    def test_a_view_that_has_nothing_to_draw_says_why(self):
        for view, only, why in (('requirement', None, 'needs --id'), ('states', 'REQ-001', 'no state model'),
                                ('data', 'ENV-999', 'no environment'), ('map', 'TERM-001', 'not a goal')):
            with self.subTest(view=view), self.assertRaisesRegex(ValueError, why):
                diagrams.diagram(self.spec, view, only)

    def test_the_command_checks_the_file_first_and_never_overwrites(self):
        with tempfile.TemporaryDirectory(prefix='axiomspec-diagram-') as directory:
            root = Path(directory)
            result = cli('diagram', LEDGER, cwd=root)
            self.assertEqual((result.returncode, result.stdout), (0, diagrams.diagram(self.spec, 'map')), result.stderr)
            self.assertEqual(cli('diagram', LEDGER, '--output', root / 'map.mmd').returncode, 0)
            self.assertEqual((root / 'map.mmd').read_text(), result.stdout)
            self.assertNotEqual(cli('diagram', LEDGER, '--output', root / 'map.mmd').returncode, 0)
            broken = root / 'broken.json'
            broken.write_text(json.dumps(self.edited(lambda spec: spec['edges'][0].update(to='REQ-999'))))
            result = cli('diagram', broken)
            self.assertEqual((result.returncode, 'flowchart' in result.stdout), (2, False))


class LocalReads(unittest.TestCase):
    """AX-V-004 without a service: the command gives the answer of the shared query function."""

    @classmethod
    def setUpClass(cls):
        cls.spec = SPEC
        cls.snapshot = queries.Snapshot(cls.spec)

    def read(self, *arguments):
        result = cli(arguments[0], LEDGER, *arguments[1:])
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_the_four_questions_answer_as_the_service_does(self):
        for arguments, expected in ((('lookup', 'REQ-004'), queries.lookup(self.snapshot, 'REQ-004')),
                                    (('lookup', 'REQ-004', '--detail', 'full'), queries.lookup(self.snapshot, 'REQ-004', 'full')),
                                    (('context', 'REQ-001,REQ-002'), queries.context(self.snapshot, ['REQ-001', 'REQ-002'])),
                                    (('trace', '--id', 'REQ-001'), queries.trace(self.snapshot, object_id='REQ-001')),
                                    (('gaps',), queries.gaps(self.snapshot))):
            with self.subTest(arguments=arguments):
                self.assertEqual(self.read(*arguments), json.loads(json.dumps(expected)))

    def test_a_cursor_continues_the_same_question(self):
        first = self.read('context', 'REQ-001', '--scope', 'change', '--budget-bytes', '8192')
        self.assertTrue(first['next_cursor'])
        second = self.read('context', 'REQ-001', '--scope', 'change', '--budget-bytes', '8192', '--cursor', first['next_cursor'])
        self.assertFalse({i['id'] for i in first['items']} & {i['id'] for i in second['items']})

    def test_what_is_printed_stays_within_the_budget(self):
        for arguments in (('context', 'REQ-001', '--scope', 'change'), ('trace', '--id', 'REQ-001'), ('gaps',)):
            for budget in (4096, 8192):
                cursor = ()
                while cursor is not None:
                    with self.subTest(arguments=arguments, budget=budget, cursor=cursor):
                        result = cli(arguments[0], LEDGER, *arguments[1:], '--budget-bytes', budget, *cursor)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertLessEqual(len(result.stdout.encode('utf-8')), budget)
                    following = json.loads(result.stdout)['next_cursor']
                    cursor = ('--cursor', following) if following else None

    def test_code_is_read_only_when_a_repository_is_named(self):
        with tempfile.TemporaryDirectory(prefix='axiomspec-repo-') as directory:
            (Path(directory) / 'src').mkdir()
            (Path(directory) / 'src/a.py').write_text('# @req REQ-001\ndef hold():\n    pass\n')
            arguments = 'trace', LEDGER, '--path', 'src/a.py'
            self.assertEqual(json.loads(cli(*arguments, cwd=directory).stdout)['items'], [])
            found = json.loads(cli(*arguments, '--repo', directory, '--include', 'src').stdout)
            annotations = graph_index.scan(directory, ('src',))
            self.assertEqual([(i['path'], i['requirement_ids']) for i in found['items']], [('src/a.py', ['REQ-001'])])
            self.assertEqual(found, json.loads(json.dumps(queries.trace(queries.Snapshot(
                self.spec, annotations, Path(directory), graph_index.signature(directory, ('src',))), path='src/a.py'))))

    def test_a_question_that_cannot_be_answered_names_its_code(self):
        for arguments, code in ((('lookup', LEDGER, 'REQ-999'), 'NOT_FOUND'), (('trace', LEDGER), 'INVALID_PARAMETER'),
                                (('context', LEDGER, 'REQ-001', '--budget-bytes', '10'), 'INVALID_PARAMETER'),
                                (('gaps', LEDGER, '--include', 'src'), 'no --repo is given'),
                                (('gaps', LEDGER, '--repo', '/nonexistent'), 'does not exist')):
            with self.subTest(arguments=arguments):
                result = cli(*arguments)
                self.assertEqual((result.returncode, result.stdout), (4, ''))
                self.assertIn(code, result.stderr)
                self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
