"""Run the production output-policy fixture without Android, Vulkan or a GPU."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class FramegenOutput(unittest.TestCase):
    def test_targets_slots_and_actual_release_caps(self):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            self.skipTest('A native C compiler is required')
        with tempfile.TemporaryDirectory(prefix='framegen-output-') as directory:
            executable = Path(directory) / 'framegen-output'
            build = subprocess.run(
                [*compiler, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                 str(ROOT / 'games/totk/android/gfx/test_framegen_output.c'),
                 '-lm', '-o', str(executable)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            run = subprocess.run([str(executable)], capture_output=True,
                                 text=True, timeout=20)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn('framegen output:', run.stdout)
            self.assertIn('passed (CPU policy only)', run.stdout)
