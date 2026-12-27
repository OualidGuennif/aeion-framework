"""The release tool on disposable folders, and this repository's own VERSION and CHANGELOG.md.

It lives with the service tests because CI runs this folder; it needs no dependency and no git."""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / 'tools/release/release'
HEAD = '# Changelog\n\n## [Unreleased]\n'
OLD = '\n## [1.1.11] - 2026-10-01\n\n- Old.\n'
# An example with its headings at the margin, where only Markdown's rules tell them from real ones.
SHOWN = '## [Unreleased]\n- Added: x.\n'
EXAMPLES = (f'```text\n{SHOWN}```\n', f'  ```text\n{SHOWN}  ```\n', f'   ~~~~\n~~~\n{SHOWN}~~~~~\n',
            f'- ```sh\n  x\n  ```\n\n```\n{SHOWN}```\n', f'- Item.\n  ```\n{SHOWN}```\n', f'<!--\n{SHOWN}-->\n')
# Code and HTML blocks that hold a '## ' line and look closed before it when fences are only counted.
BLOCKS = ('~~~~\n~~~\n## x\n~~~~\n', '```\n```text\n## x\n```\n', '```\n    ```\n## x\n```\n', '<!--\n## x\n-->\n')


class ReleaseToolTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.next = self.root / '.VERSION.next'
        self.edition = self.root / 'AxiomSpec/qa/run_checks.py'
        self.edition.parent.mkdir(parents=True)
        self.edition.write_text("ROOT = 1\nEDITION = '1.1.11'\n")

    def release(self, *args, root=None):
        return subprocess.run([sys.executable, str(TOOL), '--root', str(root or self.root), '--date', '2026-12-26', *args],
                              capture_output=True, text=True, timeout=10)

    def write(self, version, changelog):
        (self.root / 'VERSION').write_text(version)
        (self.root / 'CHANGELOG.md').write_text(changelog)

    def state(self):
        return (self.root / 'VERSION').read_text(), (self.root / 'CHANGELOG.md').read_text()

    def test_release_dates_unreleased_names_the_edition_and_keeps_history(self):
        self.write('1.1.11\n', HEAD + '\n- Fixed: a thing.\n\n## [1.1.11] - 2026-12-25\n\n- Old.\n')
        result = self.release('patch')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.state(), ('1.1.12\n', HEAD + '\n## [1.1.12] - 2026-12-26\n\n- Package: AxiomSpec edition 1.1.11.\n'
                                        '- Fixed: a thing.\n\n## [1.1.11] - 2026-12-25\n\n- Old.\n'))
        self.assertTrue(result.stdout.startswith('Release v1.1.12\n\n- Package: AxiomSpec edition 1.1.11.\n'))
        self.assertEqual(self.release('--notes', '1.1.12').stdout, '- Package: AxiomSpec edition 1.1.11.\n- Fixed: a thing.\n')
        self.assertEqual(self.edition.read_text(), "ROOT = 1\nEDITION = '1.1.11'\n")

    def test_each_part_bumps_its_number(self):
        for part, expected in (('patch', '1.3.5\n'), ('minor', '1.4.0\n'), ('major', '2.0.0\n')):
            self.write('1.3.4\n', HEAD + '- Change.\n')
            self.assertEqual(self.release(part).returncode, 0)
            self.assertEqual((self.root / 'VERSION').read_text(), expected)

    def test_refusals_change_nothing(self):
        cases = [('1.2.0\n', HEAD + '\n## [1.2.0] - 2026-10-01\n\n- Old.\n', 'no lines under'),
                 ('v1.2\n', HEAD + '- Fix.\n', 'not MAJOR.MINOR.PATCH'),
                 # Another version is ahead of VERSION.
                 ('1.2.0\n', HEAD + '- Fix.\n\n## [1.3.0] - 2026-10-01\n\n- Cut.\n', 'is at 1.3.0 and VERSION at 1.2.0'),
                 ('1.2.0\n', HEAD + '- Fix.\n\n## [1.2.0] - 2026-10-02\n\n- B.\n\n## [1.2.1] - 2026-10-01\n\n- A.\n',
                  'already has a section for 1.2.1')]
        for version, changelog, message in cases:
            self.write(version, changelog)
            result = self.release('patch')
            self.assertEqual(result.returncode, 1)
            self.assertIn(message, result.stderr)
            self.assertEqual(self.state(), (version, changelog))
        self.write('1.2.0\n', HEAD + '- Fix.\n')
        self.edition.write_text('EDITION = unknown\n')
        self.assertIn('does not state the package EDITION', self.release('patch').stderr)
        self.assertEqual(self.state(), ('1.2.0\n', HEAD + '- Fix.\n'))
        self.assertEqual(self.release('--notes', '9.9.9').returncode, 1)

    def refused(self, changelog, message, *args):
        self.write('1.1.11\n', changelog)
        result = self.release(*(args or ['minor']))
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertTrue(result.stderr.startswith('FAIL '), result.stderr)
        self.assertIn(message, result.stderr)
        self.assertEqual(self.state(), ('1.1.11\n', changelog))

    def test_planned_lines_are_never_dropped_for_the_notes_of_an_old_section(self):
        # VERSION was put back: the section that stands is another release, not this one stopped on the way.
        self.refused(HEAD + '\n- Planned.\n\n## [1.2.0] - 2026-10-01\n\n- Old notes.\n', 'already has a section for 1.2.0 ')

    def test_a_changelog_that_does_not_match_the_release_is_refused(self):
        for changelog, message in (
                (HEAD + '- Fix.\n\n## [1.2.0] - 2026-12-26\n\n- Cut.\n' + OLD, 'already has a section for 1.2.0 '),
                (HEAD + '\n## [1.2.0] - 2026-10-01\n\n- Cut.\n' + OLD, 'restore the one of the two files that was changed'),
                (HEAD + '- Fix.\n' + OLD + '\n## [1.2.0] - 2026-12-26\n\n- Cut.\n', 'already has a section for 1.2.0 '),
                (HEAD + '- Fix.\n\n## [1.1.12] - 2026-10-02\n\n- Cut.\n' + OLD, 'is at 1.1.12 and VERSION at 1.1.11'),
                (HEAD + '\n## [1.1.12] - 2026-12-26\n\n- Cut.\n' + OLD, 'is at 1.1.12 and VERSION at 1.1.11'),
                ('# Changelog\n' + OLD, "has 0 '## [Unreleased]' lines and needs one\n"),
                ('# Changelog\n\n## [Unreleased] soon\n\n- Fix.\n' + OLD, "keep '## [Unreleased]' alone on its line"),
                (HEAD + '- Fix:\n\n  ```\n## x\n  ```\n' + OLD, "line 6 may open a code or HTML block, so where '## [Unreleased]' starts"),
                ('```\n' + HEAD + '- Added: x.\n```\n' + OLD, 'line 1 may open a code or HTML block')):
            with self.subTest(changelog=changelog):
                self.refused(changelog, message)

    def test_a_second_unreleased_line_is_refused_wherever_it_is(self):
        for example in (*EXAMPLES, SHOWN):
            for changelog in (f'# Changelog\n\n{example}\n## [Unreleased]\n\n- Real.\n{OLD}',
                              f'{HEAD}\n- Real:\n\n{example}{OLD}'):
                with self.subTest(changelog=changelog):
                    self.refused(changelog, "has 2 '## [Unreleased]' lines")

    def test_notes_that_a_code_block_makes_uncertain_are_refused(self):
        self.refused(HEAD + '\n## [1.2.0] - 2026-10-01\n\n- Shown:\n\n```\n## x\n```\n\n- Last.\n' + OLD,
                     "line 9 may open a code or HTML block, so where '## [1.2.0] - 2026-10-01' starts", '--notes', '1.2.0')
        # The first section with this number is an example, closed only after another heading.
        example = '```\n## [1.2.0] - 2026-01-01\n- Shown.\n## [1.1.0] - 2026-01-01\n```\n\n'
        self.refused(HEAD.replace('## ', example + '## ') + '\n## [1.2.0] - 2026-10-01\n\n- Real.\n',
                     "line 3 may open a code or HTML block, so where '## [1.2.0] - 2026-01-01' starts", '--notes', '1.2.0')

    def test_a_section_with_a_code_or_html_block_is_refused(self):
        # The last two have no '## ' line at the margin: refused as well, the tool does not parse Markdown.
        for block in (*BLOCKS, '```\n ## x\n```\n', '```\nx\n```\n'):
            with self.subTest(block=block):
                self.refused(HEAD + '\n' + block + '\n- Last.\n' + OLD, 'line 5 may open a code or HTML block')
                self.refused(HEAD + '\n## [1.2.0] - 2026-10-01\n\n' + block + '\n- Last.\n' + OLD,
                             'line 7 may open a code or HTML block', '--notes', '1.2.0')

    def test_text_that_opens_no_block_and_blocks_of_older_sections_are_released(self):
        lines = '- Fix: a wrapped\n  line, then\n```x``` in the text.\n'
        notes = '- Package: AxiomSpec edition 1.1.11.\n' + lines
        for block in BLOCKS:
            with self.subTest(block=block):
                old = OLD + '\n' + block
                self.write('1.1.11\n', HEAD + '\n' + lines + old)
                result = self.release('minor')
                self.assertEqual((result.returncode, result.stdout), (0, 'Release v1.2.0\n\n' + notes), result.stderr)
                self.assertEqual(self.state(), ('1.2.0\n', HEAD + '\n## [1.2.0] - 2026-12-26\n\n' + notes + old))
                self.assertEqual(self.release('--notes', '1.2.0').stdout, notes)

    def test_a_version_put_back_the_same_day_is_refused(self):
        self.write('1.1.11\n', HEAD + '\n- Fix.\n' + OLD)
        self.assertEqual(self.release('minor').returncode, 0)
        version, changelog = self.state()
        self.assertEqual((version, self.next.exists()), ('1.2.0\n', False))
        for put_back in (changelog, changelog.replace(HEAD, HEAD + '\n- Planned.\n')):
            with self.subTest(changelog=put_back):
                self.refused(put_back, 'already has a section for 1.2.0 ')
                self.assertFalse(self.next.exists())

    def test_a_prepared_version_without_its_section_starts_over(self):
        # Of another version, or of this one when the run stopped before CHANGELOG.md.
        for prepared in ('1.1.12\n', '9.9.9\n', '1.2.0\n'):
            with self.subTest(prepared=prepared):
                self.write('1.1.11\n', HEAD + '\n- Fix.\n' + OLD)
                self.next.write_text(prepared)
                result = self.release('minor')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.state(), ('1.2.0\n', HEAD + '\n## [1.2.0] - 2026-12-26\n\n'
                                                '- Package: AxiomSpec edition 1.1.11.\n- Fix.\n' + OLD))
                self.assertFalse(self.next.exists())

    def test_a_prepared_version_never_resumes_another_section(self):
        for prepared, changelog in (('1.1.12\n', HEAD + '\n## [1.2.0] - 2026-12-26\n\n- Cut.\n' + OLD),
                                    ('1.2.0\n', HEAD + OLD + '\n## [1.2.0] - 2026-12-26\n\n- Cut.\n')):
            with self.subTest(prepared=prepared):
                self.next.write_text(prepared)
                self.refused(changelog, 'already has a section for 1.2.0 ')
                self.assertEqual(self.next.read_text(), prepared)

    def test_a_release_keeps_the_mode_of_both_files(self):
        self.write('1.1.11\n', HEAD + '\n- Fix.\n' + OLD)
        modes = {'VERSION': 0o640, 'CHANGELOG.md': 0o604}
        for name, mode in modes.items():
            (self.root / name).chmod(mode)
        self.assertEqual(self.release('minor').returncode, 0)
        self.assertEqual({name: (self.root / name).stat().st_mode & 0o777 for name in modes}, modes)

    def test_a_release_stopped_another_day_is_finished_with_its_date(self):
        notes = '- Package: AxiomSpec edition 1.1.11.\n- Fix.\n'
        changelog = HEAD + '\n## [1.2.0] - 2026-10-01\n\n' + notes + OLD
        self.refused(changelog, 'already has a section for 1.2.0 ')
        self.next.write_text('1.2.0\n')
        result = self.release('minor')
        self.assertEqual((result.returncode, result.stdout), (0, 'Release v1.2.0\n\n' + notes), result.stderr)
        self.assertEqual(self.state(), ('1.2.0\n', changelog))
        self.assertFalse(self.next.exists())

    def test_a_mention_of_the_heading_in_the_introduction_is_not_the_heading(self):
        intro = '# Changelog\n\nEach change adds a line under `## [Unreleased]`, then ## [9.9.9] and\n### [Unreleased] stay text.\n\n'
        self.write('1.1.11\n', intro + '## [Unreleased]\n\n- Fix.\n\n## [1.1.11] - 2026-12-25\n\n- Old.\n')
        self.assertEqual(self.release('patch').returncode, 0)
        self.assertEqual(self.state(), ('1.1.12\n', intro + '## [Unreleased]\n\n## [1.1.12] - 2026-12-26\n\n'
                                        '- Package: AxiomSpec edition 1.1.11.\n- Fix.\n\n## [1.1.11] - 2026-12-25\n\n- Old.\n'))
        # Only the mention: there is no section to release.
        self.write('1.1.11\n', intro + '## [1.1.11] - 2026-12-25\n\n- Old.\n')
        self.assertIn("has 0 '## [Unreleased]' lines", self.release('patch').stderr)
        self.write('1.1.11\n', HEAD + '- A.\n\n## [Unreleased]\n\n- B.\n')
        self.assertIn("has 2 '## [Unreleased]' lines", self.release('patch').stderr)
        self.assertEqual((self.root / 'VERSION').read_text(), '1.1.11\n')

    def test_a_release_stopped_anywhere_is_finished_by_the_same_command(self):
        loader = importlib.machinery.SourceFileLoader('release_tool', str(TOOL))
        tool = importlib.util.module_from_spec(importlib.util.spec_from_loader('release_tool', loader))
        with mock.patch.object(sys, 'dont_write_bytecode', True):
            loader.exec_module(tool)
        before = ('1.1.11\n', HEAD + '\n- Fix.\n\n## [1.1.11] - 2026-12-25\n\n- Old.\n')

        def run(broken=lambda call: False):
            """One run in which the numbered file operations that match fail. Returns code, output and their number."""
            calls = []

            def guarded(operation, real):
                def call(*args, **kwargs):
                    calls.append(operation)
                    if broken(len(calls)):
                        if operation == 'fdopen':
                            os.close(args[0])
                        raise OSError(28, 'No space left on device')
                    return real(*args, **kwargs)
                return call
            output, errors = io.StringIO(), io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(tool.tempfile, 'mkstemp', guarded('mkstemp', tempfile.mkstemp)))
                for name in ('fdopen', 'fsync', 'chmod', 'replace', 'unlink'):
                    stack.enter_context(mock.patch.object(tool.os, name, guarded(name, getattr(os, name))))
                stack.enter_context(contextlib.redirect_stdout(output))
                stack.enter_context(contextlib.redirect_stderr(errors))
                code = tool.main(['patch', '--root', str(self.root), '--date', '2026-12-26'])
            return code, output.getvalue(), len(calls)

        self.write(*before)
        code, message, operations = run()
        after = self.state()
        self.assertEqual((code, after[0], operations), (0, '1.1.12\n', 11))
        half = (before[0], after[1])
        seen = set()
        for first in range(1, operations + 1):
            # The operation fails once, or it and all that follow fail, the clean-up included.
            for broken in (lambda call: call == first, lambda call: call >= first):
                self.write(*before)
                self.assertEqual(run(broken)[0], 1)
                self.assertIn(self.state(), (before, half))
                seen.add(self.state())
                self.assertEqual(run()[:2], (0, message))
                self.assertEqual(self.state(), after)
                self.assertFalse(self.next.exists())
        self.assertEqual(seen, {before, half})
        self.write(*before)
        self.assertEqual(run(lambda call: call == operations)[0], 1)
        # A line added in between waits for the next release.
        self.write(before[0], after[1].replace(HEAD, HEAD + '\n- Later.\n'))
        self.assertEqual(run()[:2], (0, message))
        self.assertIn('## [Unreleased]\n\n- Later.\n', self.state()[1])

    def test_this_repository_can_publish_its_current_version(self):
        version = (REPO / 'VERSION').read_text().strip()
        notes = self.release('--notes', version, root=REPO)
        self.assertEqual(notes.returncode, 0, notes.stderr)
        self.assertIn('- Package: AxiomSpec edition ', notes.stdout)
        self.assertIn('\n## [Unreleased]\n', (REPO / 'CHANGELOG.md').read_text())


if __name__ == '__main__':
    unittest.main()
