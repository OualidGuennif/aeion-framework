"""Every pip install is checked against the sha256 hashes of the dependency lock."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
CONSTRAINTS = ROOT / 'server' / 'constraints.txt'
REQUIREMENTS = (ROOT / 'server' / 'requirements.txt', ROOT / 'AxiomSpec' / 'qa' / 'requirements-qa.txt')
PIN = re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9][A-Za-z0-9.+!_-]*)$')
HASH = re.compile(r'^--hash=sha256:[0-9a-f]{64}$')


def normalized(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def entries(path):
    return parse(path.read_text(encoding='utf-8'))


def parse(text):
    """Requirement lines of a pip file, with continuations joined and comments removed."""
    text = text.replace('\\\n', ' ')
    return [line.split('#', 1)[0].split() for line in text.splitlines() if line.split('#', 1)[0].strip()]


def lock(text=None):
    """Map each normalized name to its (version, hashes), failing on any malformed or duplicate entry."""
    pins = {}
    for fields in parse(CONSTRAINTS.read_text(encoding='utf-8') if text is None else text):
        pin = PIN.match(fields[0])
        if not pin:
            raise ValueError(f'not a name==version pin: {fields[0]}')
        hashes = fields[1:]
        if not hashes or not all(HASH.match(value) for value in hashes):
            raise ValueError(f'{fields[0]} needs only valid --hash=sha256 options')
        name = normalized(pin.group(1))
        if name in pins:
            raise ValueError(f'duplicate pin for {name}')
        pins[name] = pin.group(2), hashes
    return pins


def dockerfile_install():
    """The Dockerfile RUN instruction that installs the Python dependencies."""
    text = (ROOT / 'Dockerfile').read_text(encoding='utf-8').replace('\\\n', ' ')
    runs = [line for line in text.splitlines() if line.startswith('RUN ') and 'pip install' in line]
    if len(runs) != 1:
        raise AssertionError(f'expected one pip install in the Dockerfile, found {len(runs)}')
    return runs[0]


class DependencyLock(unittest.TestCase):
    def test_every_constraint_is_an_exact_pin_with_sha256_hashes(self):
        self.assertTrue(lock())  # lock() raises on a malformed, unhashed or duplicate entry

    def test_a_pin_without_a_hash_or_a_duplicate_pin_is_rejected(self):
        for content, error in (('h11==0.16.0\n', 'needs only valid'),
                               ('h11==0.16.0 --hash=sha256:' + '0' * 63 + '\n', 'needs only valid'),
                               ('h11>=0.16 --hash=sha256:' + '0' * 64 + '\n', 'not a name==version'),
                               ('Typing_Extensions==4.16.0 --hash=sha256:' + '0' * 64 + '\n'
                                'typing-extensions==4.16.0 --hash=sha256:' + '1' * 64 + '\n', 'duplicate')):
            with self.subTest(content=content):
                with self.assertRaisesRegex(ValueError, error):
                    lock(content)

    def test_every_requirement_is_pinned_at_its_locked_version(self):
        pins = lock()
        for path in REQUIREMENTS:
            for fields in entries(path):
                with self.subTest(file=path.name, requirement=fields[0]):
                    pin = PIN.match(fields[0])
                    self.assertIsNotNone(pin, f'{path.name}: {fields[0]} is not pinned with ==')
                    name = normalized(pin.group(1))
                    self.assertIn(name, pins, f'{path.name}: {name} is missing from constraints.txt')
                    self.assertEqual(pins[name][0], pin.group(2))

    def test_the_image_install_requires_hashes_and_is_checked(self):
        run = dockerfile_install()
        install = run[run.index('pip install'):]
        options = install.split('&&', 1)[0].split()
        for option in ('--require-hashes', '--only-binary=:all:'):
            self.assertIn(option, options)
        self.assertIn('-c /tmp/constraints.txt', ' '.join(options))
        self.assertIn('pip check', install.split('&&', 1)[1])

    def test_the_build_context_ships_the_lock(self):
        lines = (ROOT / '.dockerignore').read_text(encoding='utf-8').splitlines()
        self.assertIn('!server/constraints.txt', lines)
        allowed = lines.index('!server/constraints.txt')
        later = [line for line in lines[allowed + 1:] if line in ('server/constraints.txt', 'server/', 'server/**')]
        self.assertEqual(later, [])


if __name__ == '__main__':
    unittest.main()
