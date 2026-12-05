"""Compile-time Lab log mirroring: production selectors, parsers and precedence.

These host checks do not start Android logcat or measure diagnostic overhead.
"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from tests.test_framegen_adaptive_desired import production_function

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / 'games/totk/runtime/frontend_android.c'
PROFILE = {
    'TOTK_FRAMEGEN': 'adaptive',
    'TOTK_FRAMEGEN_ENGINE': 'qcom',
    'TOTK_FG_ADAPTIVE_SLOTS': '0',
    'TOTK_FG_OUTPUT_HZ': '120',
}


class AndroidLabLogcat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            raise unittest.SkipTest('A native C compiler is required')
        cls.temp = tempfile.TemporaryDirectory(prefix='lab-logcat-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        frontend = FRONTEND.read_text()
        parsers = frontend[frontend.index('static const char *const settings_keys[]'):
                           frontend.index('static void env_default(')]
        helper = production_function(frontend, 'android_lab_logcat_diagnostic')
        source = cls.directory / 'probe.c'
        source.write_text('''#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "framegen_output_timeline.h"
''' + parsers + helper + r'''
int main(int argc, char **argv) {
    if (argc != 3) return 2;
    settings_file(argv[1]);
    env_file(argv[2]);
    android_lab_logcat_diagnostic();
    android_lab_logcat_diagnostic(); /* existing explicit value makes this idempotent */
    const char *value=getenv("TOTK_LOGCAT");
    printf("%s\n",value ? value:"<unset>");
    return 0;
}
''')
        cls.probes = {}
        for flag in (None, '0', '1', '2'):
            binary = cls.directory / ('probe-' + str(flag))
            command = [*compiler, '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror',
                       '-Wno-unused-function', '-I', str(ROOT / 'games/totk/android/gfx'),
                       str(source), '-o', str(binary)]
            if flag is not None:
                command.insert(len(compiler), '-DTOTK_FG_LAB_DIAG_LOGCAT=' + flag)
            result = subprocess.run(command, capture_output=True, text=True, timeout=30)
            if result.returncode:
                raise AssertionError(result.stdout + result.stderr)
            cls.probes[flag] = binary

    def run_probe(self, *, flag='1', profile=None, inherited=None, developer=''):
        with tempfile.TemporaryDirectory(dir=self.directory) as temporary:
            directory = Path(temporary)
            menu = directory / 'settings.env'
            dev = directory / 'totk.env'
            menu.write_text(''.join(f'{key}={value}\n' for key, value in
                                    (PROFILE if profile is None else profile).items()))
            dev.write_text(developer)
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith(('TOTK_', 'DM_'))}
            env.update(inherited or {})
            result = subprocess.run([str(self.probes[flag]), str(menu), str(dev)],
                                    env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout.rstrip('\n'), result.stderr

    def test_regular_and_non_one_build_flags_do_not_enable_mirroring(self):
        for flag in (None, '0', '2'):
            with self.subTest(flag=flag):
                value, log = self.run_probe(flag=flag,
                    inherited={'TOTK_FG_LAB_DIAG_LOGCAT': '1'})
                self.assertEqual(value, '<unset>')
                self.assertNotIn('[totk-lab-diagnostic]', log)

    def test_diagnostic_profile_targets_enable_once(self):
        for target in ('30', '60', '77', '90', '120'):
            with self.subTest(target=target):
                value, log = self.run_probe(profile={**PROFILE, 'TOTK_FG_OUTPUT_HZ': target})
                self.assertEqual(value, '1')
                self.assertEqual(log.count('[totk-lab-diagnostic]'), 1)
                self.assertIn('timing evidence excluded', log)

    def test_nonselected_or_invalid_profile_does_not_enable(self):
        for key, value in (('TOTK_FRAMEGEN', 'off'), ('TOTK_FRAMEGEN', 'locked'),
                           ('TOTK_FRAMEGEN_ENGINE', 'lsfg'), ('TOTK_FRAMEGEN_ENGINE', 'mako'),
                           ('TOTK_FG_ADAPTIVE_SLOTS', '1'),
                           ('TOTK_FG_ADAPTIVE_SLOTS', 'invalid'), ('TOTK_FG_OUTPUT_HZ', '0120'),
                           ('TOTK_FG_OUTPUT_HZ', '121'), ('TOTK_FG_OUTPUT_HZ', '')):
            with self.subTest(key=key, value=value):
                observed, log = self.run_probe(profile={**PROFILE, key: value})
                self.assertEqual(observed, '<unset>')
                self.assertNotIn('[totk-lab-diagnostic]', log)
        observed, _ = self.run_probe(profile={})
        self.assertEqual(observed, '<unset>')

    def test_every_explicit_environment_value_is_preserved(self):
        for explicit in ('0', '1', '', 'off', 'invalid'):
            with self.subTest(explicit=explicit):
                value, log = self.run_probe(inherited={'TOTK_LOGCAT': explicit})
                self.assertEqual(value, explicit)
                self.assertNotIn('[totk-lab-diagnostic]', log)

    def test_developer_file_wins_before_diagnostic_selection(self):
        for explicit in ('0', '1', '', 'off', 'invalid'):
            with self.subTest(explicit=explicit):
                value, log = self.run_probe(inherited={'TOTK_LOGCAT': '1'},
                    developer='TOTK_LOGCAT=' + explicit + '\n')
                self.assertEqual(value, explicit)
                self.assertNotIn('[totk-lab-diagnostic]', log)
        value, log = self.run_probe(developer='TOTK_FRAMEGEN=off\n')
        self.assertEqual(value, '<unset>')
        self.assertNotIn('[totk-lab-diagnostic]', log)

    def test_startup_places_diagnostic_after_env_files_before_mirror(self):
        startup = production_function(FRONTEND.read_text(), 'start_game')
        menu = startup.index('settings_file(p);')
        developer = startup.index('env_file(p);')
        diagnostic = startup.index('android_lab_logcat_diagnostic();')
        mirror = startup.index('log_mirror_start();')
        self.assertLess(menu, developer)
        self.assertLess(developer, diagnostic)
        self.assertLess(diagnostic, mirror)


if __name__ == '__main__':
    unittest.main()
