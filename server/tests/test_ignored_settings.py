"""Git keeps the settings of a machine out of this repository. The names are only asked about: no file is written.

It lives with the service tests because CI runs this folder."""
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]


class IgnoredSettings(unittest.TestCase):
    def test_this_repository_ignores_every_env_file_except_the_example(self):
        result = subprocess.run(['git', 'check-ignore', '--no-index', '--verbose', '.env', '.env.local', '.env.example'],
                                cwd=ROOT, capture_output=True, text=True, timeout=10)
        # Git names the file whose rule decides: a rule of this machine, or of this clone alone, does not count.
        ignored = re.findall(r'^\.gitignore:\d+:(?!!).*\t(.+)$', result.stdout, re.M)
        self.assertEqual(ignored, ['.env', '.env.local'], result.stderr)


if __name__ == '__main__':
    unittest.main()
