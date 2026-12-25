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


class ReleaseToolTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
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
                 # Another release was started and must be finished first.
                 ('1.2.0\n', HEAD + '- Fix.\n\n## [1.3.0] - 2026-10-01\n\n- Cut.\n', 'the release of 1.3.0 is started'),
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

    def test_a_mention_of_the_heading_in_the_introduction_is_not_the_heading(self):
        intro = '# Changelog\n\nEach change adds a line under `## [Unreleased]`, then ## [9.9.9] and\n### [Unreleased] stay text.\n\n'
        self.write('1.1.11\n', intro + '## [Unreleased]\n\n- Fix.\n\n## [1.1.11] - 2026-12-25\n\n- Old.\n')
        self.assertEqual(self.release('patch').returncode, 0)
        self.assertEqual(self.state(), ('1.1.12\n', intro + '## [Unreleased]\n\n## [1.1.12] - 2026-12-26\n\n'
                                        '- Package: AxiomSpec edition 1.1.11.\n- Fix.\n\n## [1.1.11] - 2026-12-25\n\n- Old.\n'))
        # Only the mention: there is no section to release.
        self.write('1.1.11\n', intro + '## [1.1.11] - 2026-12-25\n\n- Old.\n')
        self.assertIn('no lines under', self.release('patch').stderr)
        self.write('1.1.11\n', HEAD + '- A.\n\n## [Unreleased]\n\n- B.\n')
        self.assertIn('2 ## [Unreleased] headings', self.release('patch').stderr)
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
        self.assertEqual((code, after[0], operations), (0, '1.1.12\n', 10))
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
        self.assertEqual(seen, {before, half})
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
