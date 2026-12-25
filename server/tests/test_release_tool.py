"""The release tool on disposable folders, and this repository's own VERSION and CHANGELOG.md.

It lives with the service tests because CI runs this folder; it needs no dependency and no git."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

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
                 ('1.2.0\n', HEAD + '- Fix.\n\n## [1.2.1] - 2026-10-01\n\n- Cut.\n', 'already has a section for 1.2.1')]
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

    def test_this_repository_can_publish_its_current_version(self):
        version = (REPO / 'VERSION').read_text().strip()
        notes = self.release('--notes', version, root=REPO)
        self.assertEqual(notes.returncode, 0, notes.stderr)
        self.assertIn('- Package: AxiomSpec edition ', notes.stdout)
        self.assertIn('\n## [Unreleased]\n', (REPO / 'CHANGELOG.md').read_text())


if __name__ == '__main__':
    unittest.main()
